"""``xenio code``: XENIO Code from the terminal.

    xenio code                                        the interactive terminal (Esc stops, Shift+Tab mode, /help)
    xenio code -p "fix the failing test"              headless: works, prints the answer, exits (scripts, CI)
        --output-format text|json|stream-json         text (default), one JSON result, or every event as a JSON line
        --model nabh:deepseek-v4-pro                  which model (see --models)
        --mode default|accept_edits|plan              what may happen without asking
        --allow "Bash(npm test:*)" --deny "Read(secrets/**)"   rules (repeatable)
        --cwd PATH                                    the project (default: here)
        --resume ID | --continue                      carry on a session (the last one here, with --continue)
    xenio code --stdio                                the engine, for the VS Code extension and editors (JSON-RPC on stdio)
    xenio code --models                               the measured models
    xenio code --sessions                             recent sessions here

Headless has nobody to ask, so anything that would ask you is refused unless a rule or the mode allows it (as with
Claude Code's -p): use --mode accept_edits and --allow rules for the commands it may run.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path


def _data_dir() -> Path:
    try:
        from app.config import load_settings

        return Path(load_settings().data_dir)
    except Exception:  # noqa: BLE001 - a broken XENIO config still lets the coder run
        return Path.home() / ".local" / "share" / "xenio"


def _quiet_logging(folder: Path) -> None:
    """Nothing but the protocol (or the answer) may reach stdout."""
    root = logging.getLogger()
    for h in list(root.handlers):
        root.removeHandler(h)
    folder.mkdir(parents=True, exist_ok=True)
    handler = logging.FileHandler(folder / "xenio-code.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="xenio code", description="XENIO Code: a coding agent in your terminal and editor.")
    from app.code import __version__

    p.add_argument("--version", action="version", version=f"XENIO Code {__version__}")
    p.add_argument("-p", "--print", dest="prompt", help="work on this request without the interactive UI, print the answer")
    p.add_argument("--output-format", choices=("text", "json", "stream-json"), default="text")
    p.add_argument("--model")
    p.add_argument("--mode", choices=("default", "accept_edits", "plan", "auto"), default="default")
    p.add_argument("--allow", action="append", default=[], metavar="RULE")
    p.add_argument("--deny", action="append", default=[], metavar="RULE")
    p.add_argument("--cwd", default=".")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--resume", metavar="SESSION_ID")
    g.add_argument("--continue", dest="cont", action="store_true")
    p.add_argument("--stdio", action="store_true", help="run the engine for an editor (JSON-RPC over stdio)")
    p.add_argument("--models", action="store_true")
    p.add_argument("--setup", action="store_true", help="set or change the model key: one question")
    p.add_argument("--sessions", action="store_true")
    p.add_argument("--trust", action="store_true", help="apply this folder's hooks, MCP servers and allow rules (headless)")
    return p


async def headless(args, store, out=sys.stdout) -> int:
    from app.code.loop import Agent
    from app.code.models import first_model
    from app.code.permissions import Permissions, Rules
    from app.code.server import DEFAULT_FALLBACKS

    cwd = Path(args.cwd).expanduser().resolve()
    if args.resume:
        session = store.load(args.resume)
    elif args.cont:
        session = store.latest(cwd) or store.new(cwd, args.model or first_model(), args.mode)
    else:
        session = store.new(cwd, args.model or first_model(), args.mode)
    if args.model:
        session.model = args.model
    session.mode = args.mode
    events: list[dict] = []

    def emit(update: dict) -> None:
        events.append(update)
        if args.output_format == "stream-json":
            out.write(json.dumps({"type": "update", "sessionId": session.id, **update}, ensure_ascii=False) + "\n")
            out.flush()
        elif args.output_format == "text":
            if update["kind"] == "text":
                if events[-2:-1] and events[-2]["kind"] != "text" and any(e["kind"] == "text" for e in events[:-1]):
                    out.write("\n\n")  # a new message after tools: its own paragraph, never glued to the last one
                out.write(update["text"])
                out.flush()
            elif update["kind"] == "tool_end" and not update.get("ok"):
                print(f"\n[{update['tool']} {update.get('target', '')}: {update.get('summary', '')}]", file=sys.stderr)
            elif update["kind"] in ("error", "notice", "model_switched"):
                print(f"\n[{update.get('text') or update.get('why') or ''} {update.get('model', '')}]".rstrip(), file=sys.stderr)

    async def ask(tool, target, summary) -> str:
        return "deny"  # headless: nobody to ask; rules and the mode decide

    from app.code import extensions
    from app.code import settings as settings_mod

    conf = settings_mod.load(cwd, trust_all=bool(getattr(args, "trust", False)))
    for problem in conf.problems:
        print(f"[settings: {problem}]", file=sys.stderr)
    if conf.needs_trust:
        print("[this folder's settings want to run hooks/MCP servers or skip questions; ignored (pass --trust to apply):"
              + "; ".join(settings_mod.describe_untrusted(conf.untrusted)) + "]", file=sys.stderr)
    perms = Permissions(Path(session.cwd), args.mode if args.mode != "default" or not conf.mode else conf.mode,
                        Rules(allow=[*conf.allow, *args.allow], deny=[*conf.deny, *args.deny]))
    agent = Agent(session, store, ask, emit, permissions=perms, fallbacks=[m for m in DEFAULT_FALLBACKS if m != session.model], settings=conf)
    prompt = args.prompt
    if prompt.startswith("/"):
        name, _, rest = prompt[1:].partition(" ")
        custom = extensions.commands(cwd)
        if name in custom:
            prompt = extensions.expand(custom[name], rest.strip())
    try:
        reason = await agent.run(prompt)
    finally:
        agent.close()
    final = next((m.get("content") for m in reversed(session.messages) if m.get("role") == "assistant" and m.get("content")), "")
    if args.output_format == "text":
        out.write("\n")
    elif args.output_format == "json":
        out.write(json.dumps({"type": "result", "sessionId": session.id, "stopReason": reason, "result": final, "model": session.model,
                              "usage": session.usage, "tools": [e for e in events if e["kind"] == "tool_end"]}, ensure_ascii=False) + "\n")
    else:
        out.write(json.dumps({"type": "result", "sessionId": session.id, "stopReason": reason, "result": final, "usage": session.usage}) + "\n")
    return 0 if reason == "end_turn" else 1


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.setup:
        from app.firstrun import run_code

        return run_code()
    data = _data_dir()
    _quiet_logging(data / "logs")
    from app.code.sessions import SessionStore

    store = SessionStore(data / "code" / "sessions")
    if args.models:
        from app.code.server import measured_models

        for m in measured_models():
            print(f"{m['id']:48s} {('~' + str(m['seconds']) + 's') if m['seconds'] else '':7s} {m['note']}")
        return 0
    if args.sessions:
        for s in store.list(Path(args.cwd).resolve()):
            print(f"{s['id']}  {s['messages']:3d} messages  {s['model']}  {s['title']}")
        return 0
    if args.stdio:
        from app.code.models import first_model
        from app.code.server import Engine, serve_stdio

        asyncio.run(serve_stdio(Engine(store, default_model=first_model())))
        return 0
    if args.prompt:
        return asyncio.run(headless(args, store))
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("xenio code needs a terminal for the interactive mode; use -p \"your request\" in scripts, or --stdio for an editor.",
              file=sys.stderr)
        return 2
    from app.code.models import first_model
    from app.code.permissions import Rules
    from app.code.tui import run_terminal

    from app.code import settings as settings_mod

    cwd = Path(args.cwd).expanduser().resolve()
    conf = settings_mod.load(cwd)
    return run_terminal(store, model=args.model or conf.model or first_model(),
                        mode=args.mode if args.mode != "default" else (conf.mode or "default"), cwd=cwd,
                        rules=Rules(allow=list(args.allow), deny=list(args.deny)), resume=args.resume or "", cont=args.cont,
                        history=data / "code" / "history", settings=conf)


if __name__ == "__main__":
    raise SystemExit(main())
