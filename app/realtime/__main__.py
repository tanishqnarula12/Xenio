"""Drive the real-time agent from a terminal and see every step with its time:

    python -m app.realtime "search for headphones and open the second result"
    python -m app.realtime --prefetch "..."        # plan while "speaking" (the voice path), then run
    python -m app.realtime --steer 3.0 "no, the Bose one" "search for headphones and open the first result"
    python -m app.realtime --read                  # only show what the agent sees now
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.realtime")
    ap.add_argument("task", nargs="?", default="")
    ap.add_argument("--read", action="store_true", help="print the screen table and exit")
    ap.add_argument("--prefetch", action="store_true", help="plan during a simulated 1.2 s of speech first")
    ap.add_argument("--steer", nargs=2, metavar=("SECONDS", "WORDS"), help="say WORDS after SECONDS")
    ap.add_argument("--yes", action="store_true", help="answer yes to a confirmation")
    ap.add_argument("--scope", default="", help="act only while this app is in front (e.g. XenioLab)")
    args = ap.parse_args(argv)

    from app.config import load_settings
    from app.integrations import nabh

    settings = load_settings()
    nabh.configure(settings.hermes.nabh.env())
    from app.realtime import Runtime

    rt = Runtime()
    t0 = [time.monotonic()]

    def show(kind: str, **data) -> None:
        print(f"  {int((time.monotonic() - t0[0]) * 1000):>6} ms  {kind:<9} {json.dumps(data, ensure_ascii=False)[:160]}")

    rt.on_event = show
    agent = rt.agent
    if agent is None:
        print("No Nabh key: the real-time agent needs one (XENIO_NABH_API_KEY / STT_API_KEY in .env).")
        return 2
    if args.read:
        snap = agent.screen.read()
        print(f"read in {snap.read_ms:.0f} ms\n{snap.table()}")
        return 0
    if not args.task:
        ap.error("a task is needed")

    async def go() -> int:
        if args.prefetch:
            t0[0] = time.monotonic()
            agent.prefetch(args.task)
            await asyncio.sleep(1.2)  # the user is still talking; the turn ends ~0.55 s after their last word
        t0[0] = time.monotonic()
        steer = None
        if args.steer:
            async def later():
                await asyncio.sleep(float(args.steer[0]))
                show("user", said=args.steer[1])
                rt.steer(args.steer[1])
            steer = asyncio.ensure_future(later())
        result = await rt.run(args.task, scope=args.scope)
        if steer:
            steer.cancel()
        while result is not None and result.status == "needs_yes" and args.yes and args.scope:
            print(f"  XENIO asks: {result.say}  -> answering yes")
            again = rt.follow_up("yes")
            if again is None:
                break
            task, kw = again
            t0[0] = time.monotonic()
            result = await rt.run(task, **kw)
        print(f"\nstatus={result.status}  say={result.say!r}")
        print(f"total {result.ms:.0f} ms, first action {result.first_action_ms:.0f} ms, turns {result.turns}")
        for s in result.steps:
            print(f"   {'ok ' if s.ok else 'NO '} {s.line}  ->  {s.note}  ({s.ms:.0f} ms)")
        for t in result.timings:
            print("   turn", json.dumps(t))
        return 0 if result.status == "done" else 1

    return asyncio.run(go())


if __name__ == "__main__":
    sys.exit(main())
