"""XENIO entry point.

    python -m app.main                    terminal text mode
    python -m app.main --voice            voice mode (wake word -> STT -> Hermes -> TTS)
    python -m app.main --ui               XENIO's interface in your browser (http://127.0.0.1:8765)
    python -m app.main --health           system check
    python -m app.main --connect-google   sign in to Google for Calendar + Gmail (read-only mail)
    python -m app.main --briefing         print the daily briefing (no model call)
    python -m app.main --tick             run due scheduled checks once and show new notifications
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys

try:  # started with a Python that does not have XENIO's packages (e.g. plain `python` outside the venv)
    import dotenv  # noqa: F401
    import httpx  # noqa: F401
except ModuleNotFoundError as _missing:
    sys.exit(f"XENIO's packages are not installed for this Python ({sys.executable}): missing '{_missing.name}'.\n"
             "Start XENIO with the project's virtual environment:\n"
             + ("    .\\.venv\\Scripts\\python.exe -m app.main --voice\n"
                "or activate it first:  .\\.venv\\Scripts\\Activate.ps1" if os.name == "nt" else
                "    .venv/bin/python -m app.main --voice\nor activate it first:  source .venv/bin/activate"))

from app import __version__, host
from app.config import PROJECT_ROOT, ConfigError, Settings, default_hermes_home, load_settings
from app.hermes.adapter import create_hermes_client
from app.logging_setup import event, setup_logging
from app.memory.manager import MemoryManager
from app.orchestrator import Orchestrator
from app.safety.permissions import PermissionGate
from app.safety.policy import PathPolicy

log = logging.getLogger("xenio.main")


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m app.main", description="XENIO personal AI (powered by Hermes)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--voice", action="store_true", help="voice mode: wake word, speech in, speech out")
    mode.add_argument("--ui", action="store_true", help="XENIO's interface in your browser (local only)")
    mode.add_argument("--health", action="store_true", help="run the system check and exit")
    mode.add_argument("--setup", action="store_true", help="set XENIO up, or change its key: one question, then it speaks (xenio setup)")
    mode.add_argument(
        "--install-guard", action="store_true", help="install/update the xenio-guard Hermes plugin (safety policy)"
    )
    mode.add_argument("--mic-test", action="store_true", help="show live microphone levels for 10 s")
    mode.add_argument("--barge-in-test", action="store_true", help="check that you can interrupt XENIO while it talks")
    mode.add_argument("--connect-google", action="store_true",
                      help="sign in to Google (Calendar + read-only Gmail) with your own OAuth client")
    mode.add_argument("--disconnect-google", action="store_true", help="revoke and delete XENIO's Google sign-in")
    mode.add_argument("--backup-now", action="store_true", help="make an encrypted backup to Google Drive now")
    mode.add_argument("--restore-backup", nargs="?", const="latest", metavar="FILE",
                      help="put a backup back (XENIO must be stopped): the newest in Drive, or a .xenio FILE")
    mode.add_argument("--briefing", action="store_true", help="print the daily briefing from the connected services")
    mode.add_argument("--tick", action="store_true", help="run due scheduled checks once (guarded) and print notifications")
    mode.add_argument("--desktop-stats", action="store_true",
                      help="what seeing and acting on the desktop really cost (measured: latency per stage, failures)")
    parser.add_argument("--client-file", help="with --connect-google: path of the downloaded client_secret*.json")
    parser.add_argument("--open", action="store_true", help="with --setup: open XENIO at the end")
    parser.add_argument("--no-questions", action="store_true", help="with --setup: ask nothing (the key can come later)")
    parser.add_argument("--live", action="store_true", help="with --health: also make real Hermes/STT/TTS calls")
    parser.add_argument("--no-wake", action="store_true", help="with --voice: press Enter to talk instead of a wake word")
    parser.add_argument("--new-session", action="store_true", help="start a fresh Hermes conversation")
    parser.add_argument("--engineer", metavar="REQUEST", help="V6: have the engineering team work on a repository")
    parser.add_argument("--repo", help="with --engineer: the repository folder")
    parser.add_argument("--project", help="with --engineer: a project XENIO knows (its local folder is used)")
    parser.add_argument("--mode", choices=["change", "plan", "explain", "review", "test"],
                        help="with --engineer: what kind of work (default: from the request)")
    parser.add_argument("--yes", action="store_true", help="with --engineer: start a team plan without asking")
    parser.add_argument("--ui-port", type=int, default=8765, help="with --ui: the local port (default 8765)")
    parser.add_argument("--no-browser", action="store_true", help="with --ui: print the address instead of opening it")
    parser.add_argument("--ui-browser", action="store_true",
                        help="with --ui: open Mission Control in the browser instead of its own window")
    parser.add_argument("--ui-no-orb", action="store_true",
                        help="with --ui: no floating orb or summon shortcut over your apps")
    parser.add_argument("--ui-no-voice", action="store_true",
                        help="with --ui: leave the Mac's microphone alone (no \"Hey XENIO\"; the page records itself)")
    parser.add_argument("--ui-dev-origin", action="append", default=[], metavar="ORIGIN",
                        help="with --ui: also accept requests from a development server (e.g. http://localhost:5173)")
    parser.add_argument("-v", "--verbose", action="store_true", help="show INFO logs on the console")
    parser.add_argument("--version", action="version", version=f"XENIO {__version__}")
    return parser.parse_args(argv)


def build_path_policy(settings: Settings) -> PathPolicy:
    return PathPolicy(workspace=settings.hermes.workspace, extra_roots=settings.hermes.allowed_dirs,
                      hermes_home=default_hermes_home())


def build_orchestrator(settings: Settings, gate: PermissionGate) -> Orchestrator:
    from app.hermes.guard import keep_current, restart_stale_gateway

    # Hermes' gateway keeps the XENIO code it loaded at its start: after an update, restart it before connecting
    restarted = restart_stale_gateway(settings.data_dir, settings.hermes.command, changed=keep_current())
    hermes = create_hermes_client(settings.hermes, settings.data_dir)
    paths = build_path_policy(settings)
    if settings.hermes.nabh is not None:
        from app.integrations import nabh

        nabh.configure(settings.hermes.nabh.env())
        try:  # Hermes' nabh provider (picker, fallbacks) reads the key from the Keychain: kept current, never in a file
            from app.hermes.models import sync_nabh_key

            sync_nabh_key(settings.hermes.nabh.api_key.reveal())
        except Exception:  # noqa: BLE001 - the chat still works on its main model
            log.warning("The Nabh key could not be put in the Keychain for Hermes")
    from app.teacher.tutor import Tutor, learner_note

    orchestrator = Orchestrator(hermes, gate, paths, sources_file=settings.data_dir / "sources.jsonl",
                                fast_path=build_fast_path(settings, paths), tutor=Tutor(learner=learner_note))
    orchestrator.gateway_restarted = restarted  # the UI records it in Activity
    orchestrator.stop_dir = settings.data_dir  # a stop (Ctrl+C, the UI's stop) also ends XENIO's typing at once
    return orchestrator


def build_fast_path(settings: Settings, paths):
    """XENIO's own fast path for simple commands (open apps, music, volume, time), warmed up at start."""
    if not settings.fast.enabled:
        return None
    from app.config import default_hermes_home
    from app.fastpath import FastPath
    from app.media import Music
    from app.reminders import Reminders

    reminders = Reminders(default_hermes_home(), settings.hermes.command[0])
    fast = FastPath(paths, music=Music(settings.fast.music_service, settings.fast.spotify_client_id,
                                       settings.fast.spotify_client_secret), reminders=reminders)
    fast.warm()
    return fast


def build_engineering(settings: Settings, gate: PermissionGate, paths, notifications=None):
    """V6: XENIO's engineering team (None when switched off with XENIO_ENGINEERING=false)."""
    if not settings.engineering.enabled:
        return None
    from app.engineering.service import EngineeringService

    return EngineeringService(settings, gate, paths, notifications)


VISION_MODEL = "qwen2-5-vl-72b"  # Nabh's model that looks at pictures (its OCR model only reads text)


def build_phantom(settings: Settings, ctl):
    """Phantom Mode (app/live/phantom.py): XENIO working on its own where you can see it, in any chat or on any task."""
    if sys.platform != "darwin":
        return None
    from app.desktop.safari_script import SafariScript
    from app.desktop.stop import stop_requested_since
    from app.integrations import nabh
    from app.live.chats import open_chat
    from app.live.phantom import Phantom, peek

    safari = SafariScript()

    def chat_for(_session_id: str, where: str):
        from app.tools import desktop

        try:
            hands = desktop.service()
        except Exception:  # noqa: BLE001 - no desktop hands here: the web chats still work
            hands = None
        return open_chat(where, safari, hands)

    from app.hermes.adapter import HermesAcpClient
    from app.live.writer import HermesWriter, chain, nabh_fast, nabh_model

    # Nabh's fast model first, Hermes' own model (in a connection of Phantom Mode's own) when it fails. Nabh's main model
    # is not used: it thinks first, and came back empty or after 18 s.
    hermes_writer = HermesWriter(HermesAcpClient(settings.hermes, session_file=None), asyncio.get_running_loop())
    writers, names = [], []
    model = nabh.client()
    if model is not None:  # first gpt-oss-120b (~3 s, natural Hinglish), then mistral-nemo (~2 s); Hermes took over 12 s
        writers += [nabh_model(model), nabh_fast(model)]
        names += ["gpt-oss-120b", "nabh-fast"]
    writers.append(hermes_writer)
    names.append("hermes")
    write = chain(*writers, names=tuple(names))
    write.warm = hermes_writer.warm

    def see(box):
        """A reel, post or photo shared in the chat, looked at where it is on the screen by Nabh's vision model."""
        if model is None:
            return ""
        from app.vision.capture import _mac_grab

        x, y, w, h = (float(v) for v in box)
        shot = _mac_grab(x, y, w, h, "region", 768)
        return " ".join(model.read_image(shot.data, shot.mime, ask=(
            "Someone shared this in a chat: a reel, a post or a photo. In one short sentence say what it shows (people, place, "
            "what is happening, any words on it), plainly, so a friend could reply to it."), model=VISION_MODEL, timeout=18).split())[:300]

    return Phantom(chat_for, write, changed=ctl.phantom_changed, aura=ctl.aura(), notify=ctl.phantom_notify,
                   stopped_since=lambda t: stop_requested_since(t, settings.data_dir), run_task=ctl.phantom_task, peek=peek, see=see)


def build_foundry(settings: Settings, gate: PermissionGate, paths, engineering, publish=None):
    """The team you command: it sits on top of the engineering core, and is off when that is."""
    if engineering is None:
        return None
    from app.foundry.service import FoundryService

    engineering.foundry = FoundryService(settings, gate, paths, engineering, publish=publish)
    return engineering.foundry


async def _with_engineering(settings: Settings, gate: PermissionGate, orchestrator, notifications, body):
    """Run a mode with the engineering service available to the chat's Hermes (its tool reaches it by socket)."""
    engineering = build_engineering(settings, gate, orchestrator.paths, notifications)
    if engineering is None:
        return await body()
    if hasattr(orchestrator.hermes, "extra_env"):
        orchestrator.hermes.extra_env = engineering.endpoint_env()
    foundry = build_foundry(settings, gate, orchestrator.paths, engineering)
    await engineering.serve()
    try:
        return await body()
    finally:
        await foundry.close()
        await engineering.close()


def build_proactive(settings: Settings, hermes=None):
    """Scheduled checks + notifications (V4). The tick runs Hermes' own scheduler with XENIO's guarded environment."""
    from app.notifications import NotificationCenter
    from app.proactive import ProactiveEngine

    if hermes is None:
        hermes = create_hermes_client(settings.hermes, settings.data_dir)
    notifications = NotificationCenter()
    engine = ProactiveEngine(default_hermes_home(), notifications, tick_command=[settings.hermes.command[0], "cron", "tick"],
                             env_factory=getattr(hermes, "guard_env", None))
    return notifications, (engine if settings.hermes.proactive else None)


def _share_settings_with_integrations(settings: Settings) -> None:
    """XENIO's integrations (in this process and in its Hermes) read these non-secret settings from the environment."""
    import os

    os.environ["XENIO_DATA_DIR"] = str(settings.data_dir)
    for key, value in (("XENIO_GITHUB_USER", settings.hermes.github_user),
                       ("XENIO_HIMALAYA_ACCOUNT", settings.hermes.himalaya_account)):
        if value:
            os.environ[key] = value


async def _run_text(settings: Settings, args: argparse.Namespace) -> int:
    from app.interface.console import ConsoleConfirmer, ConsoleIO, run_text_mode

    io = ConsoleIO()
    gate = PermissionGate(ConsoleConfirmer(io), timeout=settings.hermes.permission_timeout)
    orchestrator = build_orchestrator(settings, gate)
    if args.new_session:
        _forget_session(settings)
    notifications, proactive = build_proactive(settings, orchestrator.hermes)
    return await _with_engineering(settings, gate, orchestrator, notifications, lambda: run_text_mode(
        settings, orchestrator, io, MemoryManager(orchestrator.hermes), notifications, proactive))


async def _run_voice(settings: Settings, args: argparse.Namespace) -> int:
    from app.voice.assistant import run_voice_mode

    if args.new_session:
        _forget_session(settings)
    gate = PermissionGate(None, timeout=settings.hermes.permission_timeout)  # confirmer wired in voice mode
    orchestrator = build_orchestrator(settings, gate)
    notifications, proactive = build_proactive(settings, orchestrator.hermes)
    return await _with_engineering(settings, gate, orchestrator, notifications, lambda: run_voice_mode(
        settings, orchestrator, gate, push_to_talk=args.no_wake, notifications=notifications, proactive=proactive))


class _UiNotifications:
    """The notification center the engineering service writes to, the UI's milestone events, and a desktop
    notification when the team needs the user (a plan to approve, changes to apply)."""

    def __init__(self, inner, publish):
        self._inner, self._publish = inner, publish
        self.desktop = None  # set once the controller exists: UiController.desktop_notify
        self.speak = None  # and UiController.speak_notice: what the team needs from you, on XENIO's voice

    def add(self, title, message, **kw):
        self._publish("engineering.milestone", {"title": title, "message": message, "priority": kw.get("priority"),
                                                "action_required": bool(kw.get("action_required"))})
        if self.desktop is not None and (kw.get("action_required") or kw.get("priority") == "high"):
            self.desktop(title, message, "Engineering team")
        if self.speak is not None and (kw.get("action_required") or kw.get("priority") == "high"):
            self.speak(f"{title}: {message}")
        return self._inner.add(title, message, **kw) if self._inner is not None else None


def _ask_for_mac_permissions() -> None:
    """When Accessibility or Screen Recording is missing, macOS is asked once to show its own request. It names the app
    XENIO runs in, adds it to the right list in System Settings, and has a button straight to it: a person could not find
    the setting by hand, and an app rebuilt without a developer certificate loses the permission it had."""
    import json
    import time
    from pathlib import Path

    try:
        from app.desktop import macos

        missing = not macos.trusted() or not macos.screen_access()
        if not missing:
            return
        # Once for each build of the app XENIO runs in, never on every start: macOS forgets a grant only when the app
        # changes (an ad hoc signed rebuild), and asking again at each start just nagged (seen 2026-11-21)
        marker = Path(load_settings().data_dir) / "permissions_asked.json"
        who = _app_identity()
        try:
            if json.loads(marker.read_text(encoding="utf-8")).get("app") == who:
                return
        except (OSError, ValueError):
            pass
        if not macos.trusted():
            macos.trusted(prompt=True)
        if not macos.screen_access():
            macos.screen_access(request=True)
        marker.write_text(json.dumps({"app": who, "at": time.time()}), encoding="utf-8")
    except Exception:  # noqa: BLE001 - asking is a courtesy: XENIO runs without these, and its System page says what is missing
        pass


def _app_identity() -> str:
    """The app macOS gives XENIO's permissions to, as macOS tells it apart: the floating orb's signature (its code hash
    changes with each ad hoc build, never with a stable certificate), or the app that started XENIO by hand."""
    import subprocess
    from pathlib import Path

    from app.overlay import BINARY

    app = Path(BINARY).parents[2] if Path(BINARY).exists() else None
    if app is not None and os.environ.get("__CFBundleIdentifier") in (None, "", "local.xenio.orb"):
        try:
            out = subprocess.run(["/usr/bin/codesign", "-dv", "--verbose=4", str(app)], capture_output=True, text=True, timeout=5).stderr
            sig = " ".join(line for line in out.splitlines() if line.startswith(("CDHash=", "Authority=", "Identifier=")))
            authority = next((line for line in out.splitlines() if line.startswith("Authority=")), "")
            return f"orb {authority}" if authority else f"orb {sig}"
        except (OSError, subprocess.SubprocessError):
            pass
    return f"started by {os.environ.get('__CFBundleIdentifier') or os.environ.get('TERM_PROGRAM') or 'a terminal'}"


def _xenio_answers(port: int) -> str:
    """Is it XENIO that has this port? "running", "closing" (it was quit and is still ending), or "" (no). Its page says so, and that needs
    no session key."""
    import http.client
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/", timeout=1.5) as page:
            if page.headers.get("X-XENIO-Closing"):
                return "closing"
            return "running" if b"<title>XENIO" in page.read(2000) else ""
    except (OSError, http.client.HTTPException):
        return ""


def _show_running_window(port: int) -> None:
    """Asks the running XENIO to show its window, the way clicking its Dock icon does."""
    import subprocess

    from app.overlay import APP_BUNDLE, supported

    if supported() and APP_BUNDLE.exists():
        subprocess.run(["/usr/bin/open", str(APP_BUNDLE)], check=False, timeout=10)
    elif not supported():
        import urllib.request

        ask = urllib.request.Request(f"http://127.0.0.1:{port}/api/v1/window", data=b"{}", headers={"X-XENIO-Show": "1"}, method="POST")
        try:
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(ask, timeout=5).close()
        except OSError:
            print(f"Its window is at http://127.0.0.1:{port}/")


def _learned_memory(settings: Settings):
    """The memory XENIO learns from the user's chats (app/memory/learned.py), on this Mac. None when it cannot be opened: XENIO works without it."""
    from app.memory.learned import LearnedMemory, set_shared

    try:
        learned = LearnedMemory(settings.data_dir / "learned.db", settings.data_dir / "chats.db")
    except Exception:  # noqa: BLE001
        logging.getLogger("xenio").exception("The learned memory could not be opened")
        return None
    set_shared(learned)
    return learned


async def _run_ui(settings: Settings, args: argparse.Namespace) -> int:
    """XENIO's interface in the browser: the same orchestrator, gate, engineering team and scheduler as the other
    modes; the browser answers the PermissionGate's questions (app/ui)."""
    import signal
    import threading
    import webbrowser

    from app import shutdown

    answers = _xenio_answers(args.ui_port)
    if answers == "closing":  # quit and opened again at once: the last one is let go first, instead of "already running" and no window
        print("The last XENIO is still closing. Waiting for it...")
        for _ in range(60):
            await asyncio.sleep(0.25)
            answers = _xenio_answers(args.ui_port)
            if answers != "closing":
                break
    if answers == "running":  # before anything else starts: a second copy must not touch the first one's Hermes
        print("XENIO is already running. Showing its window.")
        if not args.no_browser:
            _show_running_window(args.ui_port)
        return 0

    from app.logging_setup import Redactor
    from app.safety.policy import secret_env_values
    from app.ui.approvals import WebConfirmer
    from app.ui.assistant import AssistantState
    from app.ui.controller import UiController
    from app.ui.events import EventHub
    from app.ui.server import UiServer
    from app.voice.stt import create_stt
    from app.voice.tts import create_tts

    hub = EventHub(settings.data_dir / "ui" / "activity.jsonl",
                   redact=Redactor([*settings.secret_values(), *secret_env_values()]))
    state = AssistantState()
    holder: dict = {}

    def approvals_changed(count: int) -> None:
        state.approvals = count
        if "ctl" in holder:
            holder["ctl"].publish_state()

    confirmer = WebConfirmer(hub.publish, timeout=settings.hermes.permission_timeout, on_change=approvals_changed)
    gate = PermissionGate(confirmer, timeout=settings.hermes.permission_timeout)
    if args.new_session:
        _forget_session(settings)
    orchestrator = build_orchestrator(settings, gate)
    learned = _learned_memory(settings)
    orchestrator.memory = learned  # what XENIO learns about the user from their chats, before each answer
    from app.teacher.dsa import coach as dsa_coach

    orchestrator.coach_lock = lambda: dsa_coach().lock_note()  # while a DSA problem is open: hints, never its solution
    notifications, proactive = build_proactive(settings, orchestrator.hermes)
    team_notes = _UiNotifications(notifications, hub.publish)
    engineering = build_engineering(settings, gate, orchestrator.paths, team_notes)
    foundry = build_foundry(settings, gate, orchestrator.paths, engineering, hub.publish)
    ctl = UiController(settings, orchestrator, gate, confirmer, hub, state, engineering, notifications, proactive,
                       MemoryManager(orchestrator.hermes), create_stt(settings.stt), create_tts(settings.tts))
    holder["ctl"] = ctl
    ctl.phantom = build_phantom(settings, ctl)
    if sys.platform == "darwin":
        from app import realtime

        realtime.runtime().aura = ctl.aura()  # the real-time agent drives XENIO's own cursor directly, as it acts
    from app.integrations.calendar import default_calendar

    ctl.calendar = default_calendar()  # meeting briefings (Phase 9): the user's own Google Calendar, read only
    if getattr(orchestrator, "fast", None) is not None:
        orchestrator.fast.brief = lambda: ctl.daily_brief  # "play today's brief": the brief, never Spotify
        orchestrator.fast.plan = lambda text: ctl.post.office.about_plan(text)  # "plan tomorrow: …", "I am running late"
        orchestrator.fast.outreach = lambda text: ctl.post.office.about(text)  # "who replied?"
    if engineering is not None:
        engineering.phantom = ctl.phantom
    if getattr(orchestrator, "gateway_restarted", None):
        ctl.startup_notes.append(("Hermes' gateway was restarted to load XENIO's updated code", "recovery"))
    team_notes.desktop = ctl.desktop_notify
    team_notes.speak = ctl.speak_notice
    confirmer.on_request = ctl.announce_approval
    confirmer.ask_aloud = ctl.ask_aloud
    gate.on_grant_change = ctl.grant_changed
    try:
        server = UiServer(ctl, port=args.ui_port, extra_origins=tuple(args.ui_dev_origin))
    except OSError as exc:
        print(f"The XENIO interface could not use port {args.ui_port} ({exc.strerror or exc}). Is XENIO's UI already "
              f"running? Otherwise start it with --ui-port <another port>.")
        return 1
    if engineering is not None:
        if hasattr(orchestrator.hermes, "extra_env"):
            orchestrator.hermes.extra_env = engineering.endpoint_env()
        await engineering.serve()
    server.start()
    if engineering is not None:  # XENIO Code's team mode: its door to the War Room (app/code/team.py)
        from app.code import team as code_team

        code_team.write_bridge(settings.data_dir, server.url, server.team_token)
    from app.ui.remote import Remote

    ctl.remote = Remote(ctl, settings.data_dir)  # XENIO on your phone: closed unless you left it open (Settings, Phone)
    threading.Thread(target=ctl.remote.start, name="xenio-remote-start", daemon=True).start()
    ctl.post.office.start()  # the mailroom (does nothing until you switch it on), or the line to XENIO Cloud
    if not args.ui_no_orb and ctl.ui_settings()["orb_overlay"]:
        from app.overlay import OrbHelper, supported

        if supported():  # the floating orb + summon shortcut (built on first use: ~30 s, in the background)
            ctl.overlay = OrbHelper(f"{server.url}?view=orb#token={server.token}", settings.data_dir / "orb.lock")
            ctl.overlay.on_event = ctl.record_system

            def quit_all() -> None:  # Quit means all of XENIO, by the same way out as a normal stop, and within a limit
                server.closing = True
                shutdown.arm()
                os.kill(os.getpid(), signal.SIGTERM)

            ctl.overlay.on_quit = quit_all

            def start_orb() -> None:
                # Mission Control opens in its own Mac window (XENIO Orb's), the browser only when that cannot work
                opened = ctl.overlay.start() and not args.no_browser and not args.ui_browser and ctl.overlay.open_app()
                if not opened and not args.no_browser:
                    webbrowser.open(server.launch_url())

            threading.Thread(target=start_orb, name="xenio-orb-start", daemon=True).start()
            if sys.platform == "darwin" and not os.environ.get("XENIO_CI"):
                threading.Thread(target=_ask_for_mac_permissions, name="xenio-permissions", daemon=True).start()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    if not host.MAC:  # no orb and no Mac app: a window of the browser without tabs, or a tab

        def show_window() -> None:
            if not host.open_window(server.window_url()):
                webbrowser.open(server.launch_url())

        def quit_here() -> None:
            server.closing = True
            shutdown.arm()
            loop.call_soon_threadsafe(stop.set)

        server.show, ctl.quit = show_window, quit_here
    print(f"XENIO interface: {server.url}")
    print(f"Open this address to sign in to it (it holds this session's key; do not share it):\n  {server.launch_url()}")
    if not args.no_browser and ctl.overlay is None:
        server.show() if server.show is not None and not args.ui_browser else webbrowser.open(server.launch_url())

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):  # Windows: Ctrl+C arrives as KeyboardInterrupt
            pass
    if sys.platform == "darwin":
        ctl.read_mac_notices()  # says other apps' notifications out loud, once you switched that on
    background = [asyncio.ensure_future(ctl.start()), asyncio.ensure_future(ctl.watch())]
    if learned is not None:
        from app.integrations import nabh as nabh_module
        from app.memory.learned import keep_learning

        background.append(asyncio.ensure_future(keep_learning(learned, nabh_module.client)))
    from app.teacher.dsa import keep_coaching

    background.append(asyncio.ensure_future(keep_coaching(ctl.deliver_notifications)))  # today's DSA problem ready, and the reminders
    background.append(asyncio.ensure_future(ctl.keep_briefing()))  # the daily brief, once a morning at the chosen time
    background.append(asyncio.ensure_future(ctl.watch_music()))  # the song playing now, for the agent on Home
    background.append(asyncio.ensure_future(ctl.keep_backing_up()))  # the daily encrypted backup to Google Drive, once set up
    if proactive is not None:
        background.append(asyncio.ensure_future(proactive.run_forever(deliver=ctl.deliver_notifications)))
    if not args.ui_no_voice:
        from app.ui.voice import run_ui_voice

        background.append(asyncio.ensure_future(run_ui_voice(ctl)))  # "Hey XENIO", the Mac's mic and speaker
    else:
        ctl.voice_problem = "switched off with --ui-no-voice: the page records in the browser"
    try:
        await stop.wait()
    finally:
        print("Stopping XENIO...")
        server.closing = True  # a new copy waits for this one instead of saying "already running"
        shutdown.arm()
        ctl.record_system("XENIO stopped")
        from app import realtime

        threading.Thread(target=realtime.runtime().close, daemon=True, name="xenio-rt-close").start()  # Reflex lets go of the mouse and keyboard first
        confirmer.cancel_all()
        await shutdown.cancel_all(background)  # the talk engine releases the mic and speaker
        if ctl.overlay is not None:
            ctl.overlay.stop()
        await asyncio.to_thread(ctl.post.close)
        try:  # the phone's door first, and XENIO's own Tailscale with it
            await asyncio.wait_for(asyncio.to_thread(ctl.remote.close), 6)
        except (asyncio.TimeoutError, OSError):
            pass
        server.stop()
        if engineering is not None:
            from app.code import team as code_team

            code_team.remove_bridge(settings.data_dir)
        if foundry is not None:
            await foundry.close()
        if engineering is not None:
            await engineering.close()
        await orchestrator.close()
        for speech in (ctl.stt, ctl.tts):
            if speech is not None and hasattr(speech, "aclose"):
                await speech.aclose()
    return 0


class _PrintNotifications:
    """--engineer: milestones are printed as they happen."""

    def add(self, title, message, **_kw):
        print(f"[{title}] {message}", flush=True)


async def _run_engineer(settings: Settings, args: argparse.Namespace) -> int:
    """V6 from the terminal: plan, (confirm a team plan), run, report."""
    from app.engineering.service import EngineeringError
    from app.interface.console import ConsoleConfirmer, ConsoleIO
    from app.safety.permissions import PermissionRequest
    from app.safety.policy import RiskLevel

    io = ConsoleIO()
    gate = PermissionGate(ConsoleConfirmer(io), timeout=settings.hermes.permission_timeout)
    service = build_engineering(settings, gate, build_path_policy(settings), _PrintNotifications())
    if service is None:
        print("The engineering team is switched off (XENIO_ENGINEERING=false).")
        return 1
    try:
        folder, project = service.resolve_repository(args.project or "", args.repo or "")
        run = await service.orch.plan_project(args.engineer, folder, args.mode or "", project)
        service.runs[run.id] = run
        graph = service.orch.graphs.get(run.id)
        if graph is not None:
            for task in graph.tasks.values():
                print(f"  - {task.id}: {task.title} [{task.role}] after {', '.join(task.depends_on) or 'nothing'}; "
                      f"may change: {', '.join(task.allowed_paths) or 'any file'}")
            if run.mode == "change" and len(graph.tasks) > 1 and not args.yes:
                ok = await gate.check(PermissionRequest("engineering.start", f"start the team run ({len(graph.tasks)} "
                                                        "tasks) in isolated copies", RiskLevel.CONFIRM_REQUIRED))
                if not ok.approved:
                    print("Not started.")
                    return 1
        run = await service.orch.execute_plan(run)
        print()
        print(service.report(run.id, limit=20000)["report"])
        return 0 if run.status == "done" else 1
    except EngineeringError as exc:
        print(f"Not started: {exc}")
        return 1
    finally:
        await service.close()


async def _run_backup_now(settings: Settings, args: argparse.Namespace) -> int:
    from app.backup import BackupError, Backups

    try:
        out = await asyncio.to_thread(Backups(settings.data_dir).run, "command line")
    except BackupError as exc:
        print(f"Backup failed: {exc}")
        return 1
    print(f"Backed up to Google Drive (folder \"XENIO Backups\"): {out['last_name']}, {out['last_size'] / 1e6:.1f} MB "
          f"in {out['seconds']} s, encrypted. Holds: {', '.join(out['contents'])}.")
    return 0


async def _run_restore_backup(settings: Settings, args: argparse.Namespace) -> int:
    import getpass
    from pathlib import Path

    from app.backup import BackupError, Backups, Drive, restore, xenio_is_running

    if xenio_is_running(args.ui_port):
        print("Stop XENIO first (a restore replaces the files it has open), then run this again.")
        return 1
    try:
        if args.restore_backup != "latest":
            blob, what = Path(args.restore_backup).expanduser().read_bytes(), Path(args.restore_backup).name
        else:
            service = Backups(settings.data_dir)
            drive = Drive(service.auth)
            files = await asyncio.to_thread(lambda: drive.list(drive.folder()))
            if not files:
                print("No backups in Google Drive yet.")
                return 1
            what = files[0]["name"]
            blob = await asyncio.to_thread(drive.download, files[0]["id"])
        print(f"Restoring {what}. Today's files are moved aside first, so this can be undone.")
        if input("Type RESTORE to go on: ").strip() != "RESTORE":
            print("Nothing changed.")
            return 1
        passphrase = Backups(settings.data_dir).secret.get() or getpass.getpass("Backup passphrase: ")
        out = restore(settings.data_dir, blob, passphrase)
    except (BackupError, OSError) as exc:
        print(f"Restore failed: {exc}")
        return 1
    print(f"Restored the backup of {out['created']}: {', '.join(out['restored'])}. The files it replaced are in {out['aside']}.")
    return 0


async def _run_connect_google(settings: Settings, args: argparse.Namespace) -> int:
    import webbrowser
    from pathlib import Path

    from app.integrations.base import IntegrationError
    from app.integrations.google import find_client_file, saved_client, sign_in
    from app.safety.policy import known_folders

    project = Path(__file__).resolve().parents[1]
    client = Path(args.client_file).expanduser() if args.client_file else find_client_file(
        [known_folders()["Downloads"], Path.home() / "Downloads", settings.data_dir, project,
         project / "user_required_steps"])
    if (client is None or not client.is_file()) and not args.client_file and (reuse := saved_client(settings.data_dir)):
        print("Using the OAuth client of your current Google sign-in. XENIO asks for: read-only Gmail, your calendar "
              "events, and Drive backups (only the files XENIO makes; enable the Google Drive API in your Cloud project).")
        try:
            state = await asyncio.to_thread(sign_in, reuse, webbrowser.open, folder=settings.data_dir)
        except IntegrationError as exc:
            print(f"Google sign-in failed: {exc}")
            return 1
        print(f"Google: {state.detail}." + (f"\n{state.setup}" if state.setup else ""))
        return 0 if state.connected else 1
    if client is None or not client.is_file():
        print("No Google OAuth client file found (client_secret_*.json / credentials.json in Downloads or the "
              "XENIO folder).\n"
              "One-time setup in your own Google Cloud project (docs/PERSONAL_INTEGRATIONS.md):\n"
              "  1. https://console.cloud.google.com/projectcreate  - create a project (e.g. XENIO)\n"
              "  2. https://console.cloud.google.com/apis/library   - enable Gmail API, Google Calendar API and Google Drive API\n"
              "  3. https://console.cloud.google.com/auth/audience  - External; add your Google address as a test user\n"
              "  4. https://console.cloud.google.com/apis/credentials - Create credentials > OAuth client ID > Desktop app\n"
              "     > Download JSON into Downloads\n"
              "Then run this command again (or pass --client-file PATH).")
        return 1
    print(f"Using the OAuth client {client} . XENIO asks for: read-only Gmail, your calendar events and Drive backups "
          "(only the files XENIO makes).")
    try:
        state = await asyncio.to_thread(sign_in, client, webbrowser.open)
    except IntegrationError as exc:
        print(f"Google sign-in failed: {exc}")
        return 1
    print(f"Google: {state.detail}." + (f"\n{state.setup}" if state.setup else ""))
    return 0 if state.connected else 1


async def _run_disconnect_google(settings: Settings, args: argparse.Namespace) -> int:
    from app.integrations.google import sign_out

    removed = await asyncio.to_thread(sign_out)
    print("XENIO's Google sign-in was revoked and deleted." if removed else "XENIO was not signed in to Google.")
    return 0


async def _run_briefing(settings: Settings, args: argparse.Namespace) -> int:
    from app.briefing import gather
    from app.integrations.calendar import default_calendar
    from app.integrations.email import EmailIntegration
    from app.integrations.github import GitHubIntegration
    from app.personal.projects import Projects
    from app.personal.tasks import TaskList
    from app.proactive import _public

    notifications, engine = build_proactive(settings)
    data = await asyncio.to_thread(
        gather, calendar=default_calendar(), email=EmailIntegration(), tasks=TaskList(), projects=Projects(),
        github=GitHubIntegration(), schedules=lambda: [_public(j) for j in (engine.jobs() if engine else [])],
        notifications=notifications)
    print(data.pop("summary"))
    for key, section in data.items():
        if isinstance(section, dict):
            print(f"  {key}: " + ("ok" if section.get("available") else f"unavailable - {section.get('reason')}"))
    return 0


async def _run_desktop_stats(settings: Settings, args: argparse.Namespace) -> int:
    from app.desktop import metrics

    print(metrics.describe(metrics.summary(settings.data_dir)))
    return 0


async def _run_tick(settings: Settings, args: argparse.Namespace) -> int:
    notifications, engine = build_proactive(settings)
    if engine is None:
        print("Scheduled checks are switched off (XENIO_PROACTIVE=false).")
        return 1
    due = [j.get("name") for j in engine.due()]
    print(f"Due XENIO checks: {', '.join(due) if due else 'none'}" + (" (a Hermes gateway is running them)"
                                                                      if engine.gateway_serving() else ""))
    if due:
        await engine.tick_if_due()
        if engine.last_tick_error:
            print(f"Hermes' scheduler reported: {engine.last_tick_error}")
    for note in await asyncio.to_thread(engine.collect):
        print(note.line())
    return 0


async def _run_health(settings: Settings, args: argparse.Namespace) -> int:
    from app.health import run_health

    return await run_health(settings, live=args.live)


async def _run_mic_test(settings: Settings, args: argparse.Namespace) -> int:
    from app.health import run_mic_test

    return await run_mic_test(settings)


async def _run_barge_in_test(settings: Settings, args: argparse.Namespace) -> int:
    from app.voice.assistant import run_barge_in_test

    return await run_barge_in_test(settings)


async def _run_setup(settings: Settings, args: argparse.Namespace) -> int:
    from app import firstrun

    return await firstrun.run(ask=not args.no_questions, open_it=args.open)


async def _run_install_guard(settings: Settings, args: argparse.Namespace) -> int:
    from app.hermes.guard import PLUGIN_NAME, install_guard

    backups = settings.data_dir / "backups"
    print(f"Installing the {PLUGIN_NAME} Hermes plugin (backing up Hermes config.yaml to {backups})...")
    try:
        status = await asyncio.to_thread(install_guard, settings.hermes.command, backups)
    except (OSError, RuntimeError) as exc:
        print(f"Install failed: {exc}")
        return 1
    if not status.ok:
        print(f"Installed={status.installed} up_to_date={status.up_to_date} enabled={status.enabled} - check `hermes plugins show {PLUGIN_NAME}`")
        return 1
    print(f"{PLUGIN_NAME} installed and enabled. It is active only in Hermes processes started by XENIO.")
    print(f"Undo any time with: hermes plugins disable {PLUGIN_NAME}")
    return 0


def _forget_session(settings: Settings) -> None:
    (settings.data_dir / "hermes_session.json").unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = _parse_args(argv)
    if host.WINDOWS:
        os.environ.setdefault("PYTHONUTF8", "1")  # for all that XENIO starts: Windows' own habit is still the PC's old alphabet
    if host.WINDOWS and sys.executable.lower().endswith("pythonw.exe") and argv is None:  # from the Start menu: with a hidden console, which everything
        import subprocess  # that XENIO starts then shares, so no black window ever flashes up

        subprocess.Popen([sys.executable[:-5] + ".exe", "-X", "utf8", "-m", "app.main", *sys.argv[1:]], cwd=PROJECT_ROOT, creationflags=host.NO_WINDOW, close_fds=True)
        return 0
    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"Configuration error: {exc}\nFix it in .env (see .env.example).", file=sys.stderr)
        return 2
    log_file = setup_logging(settings.logs_dir, settings.secret_values(), settings.log_level, verbose=args.verbose)
    _share_settings_with_integrations(settings)
    runners = {
        "health": _run_health,
        "install-guard": _run_install_guard,
        "setup": _run_setup,
        "mic-test": _run_mic_test,
        "barge-in-test": _run_barge_in_test,
        "connect-google": _run_connect_google,
        "disconnect-google": _run_disconnect_google,
        "backup-now": _run_backup_now,
        "restore-backup": _run_restore_backup,
        "briefing": _run_briefing,
        "tick": _run_tick,
        "desktop-stats": _run_desktop_stats,
        "engineer": _run_engineer,
        "voice": _run_voice,
        "ui": _run_ui,
        "text": _run_text,
    }
    mode = next(
        (m for m, on in (("health", args.health), ("install-guard", args.install_guard),
                         ("setup", args.setup),
                         ("mic-test", args.mic_test), ("barge-in-test", args.barge_in_test),
                         ("connect-google", args.connect_google), ("disconnect-google", args.disconnect_google),
                         ("backup-now", args.backup_now), ("restore-backup", args.restore_backup),
                         ("briefing", args.briefing), ("tick", args.tick), ("desktop-stats", args.desktop_stats), ("engineer", args.engineer),
                         ("voice", args.voice), ("ui", args.ui)) if on),
        "text",
    )
    event(log, "XENIO started", version=__version__, mode=mode, log_file=log_file)

    runner = runners[mode]
    try:
        return asyncio.run(runner(settings, args))
    except KeyboardInterrupt:
        return 130
    finally:
        event(log, "XENIO stopped", mode=mode)


if __name__ == "__main__":
    sys.exit(main())
