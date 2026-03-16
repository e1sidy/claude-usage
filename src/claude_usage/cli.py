"""CLI entry point and main orchestration."""

from __future__ import annotations

import argparse
import json
import signal
import sys
import threading
import time

from claude_usage import __version__
from claude_usage.models import PlanLimits


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    # Common args shared across all subcommands
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--hours", type=int, default=192,
        help="Lookback hours (default: 192 = 8 days)",
    )
    common.add_argument(
        "--plan", choices=["max5", "max20", "pro"], default="max5",
        help="Plan type (default: max5)",
    )
    common.add_argument(
        "--refresh", type=int, default=10,
        help="Data refresh interval in seconds (default: 10)",
    )
    common.add_argument(
        "--timezone", default="Asia/Kolkata",
        help="Display timezone (default: Asia/Kolkata)",
    )
    common.add_argument(
        "--notify", action="store_true",
        help="Send macOS notification with current status",
    )

    parser = argparse.ArgumentParser(
        prog="claude-usage",
        description="Claude Code usage monitor with real-time TUI and notifications",
        parents=[common],
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    sub = parser.add_subparsers(dest="command")
    sub.add_parser("status", help="One-shot status output", parents=[common])
    sub.add_parser("daily", help="Daily usage table", parents=[common])
    sub.add_parser("monthly", help="Monthly usage table", parents=[common])
    sub.add_parser("json", help="JSON output for integration", parents=[common])

    return parser.parse_args(argv)


def _get_plan(name: str) -> PlanLimits:
    plans = {
        "max5": PlanLimits.max5,
        "max20": PlanLimits.max20,
        "pro": PlanLimits.pro,
    }
    return plans[name]()


def _run_oneshot(args: argparse.Namespace) -> None:
    """One-shot: load data, analyze, display/notify."""
    from claude_usage.analyzer import analyze
    from claude_usage.display import build_status_text
    from claude_usage.reader import load_entries

    plan = _get_plan(args.plan)
    entries = load_entries(args.hours)
    summary = analyze(entries, plan)

    print(build_status_text(summary, args.timezone))

    if args.notify:
        from claude_usage.notify import smart_notify
        smart_notify(summary, args.timezone)


def _run_json(args: argparse.Namespace) -> None:
    """JSON output mode."""
    from claude_usage.analyzer import analyze
    from claude_usage.display import build_json_output
    from claude_usage.reader import load_entries

    plan = _get_plan(args.plan)
    entries = load_entries(args.hours)
    summary = analyze(entries, plan)

    print(json.dumps(build_json_output(summary, args.timezone), indent=2))


def _run_daily(args: argparse.Namespace) -> None:
    """Daily aggregation table."""
    from rich.console import Console

    from claude_usage.analyzer import aggregate_daily
    from claude_usage.display import build_daily_table
    from claude_usage.reader import load_entries

    entries = load_entries(args.hours)
    periods = aggregate_daily(entries, args.timezone)

    console = Console()
    console.print(build_daily_table(periods, args.timezone))


def _run_monthly(args: argparse.Namespace) -> None:
    """Monthly aggregation table."""
    from rich.console import Console

    from claude_usage.analyzer import aggregate_monthly
    from claude_usage.display import build_monthly_table
    from claude_usage.reader import load_entries

    entries = load_entries(args.hours)
    periods = aggregate_monthly(entries, args.timezone)

    console = Console()
    console.print(build_monthly_table(periods, args.timezone))


def _run_realtime(args: argparse.Namespace) -> None:
    """Real-time TUI with Rich Live display."""
    from rich.console import Console
    from rich.live import Live

    from claude_usage.analyzer import analyze
    from claude_usage.display import build_realtime_display
    from claude_usage.reader import load_entries

    console = Console()
    plan = _get_plan(args.plan)
    tz = args.timezone
    refresh = args.refresh
    stop_event = threading.Event()

    # Data holder for thread communication
    state = {"panel": None, "error": None}

    def fetch_and_render():
        try:
            entries = load_entries(args.hours)
            summary = analyze(entries, plan)
            state["panel"] = build_realtime_display(summary, tz)
            state["error"] = None

            # Send notification if enabled
            if args.notify:
                from claude_usage.notify import smart_notify
                smart_notify(summary, tz)
        except Exception as e:
            state["error"] = str(e)

    # Initial fetch
    fetch_and_render()

    if state["error"]:
        console.print(f"[red]Error: {state['error']}[/red]")
        return

    def background_loop():
        while not stop_event.is_set():
            if stop_event.wait(timeout=refresh):
                break
            fetch_and_render()

    thread = threading.Thread(target=background_loop, daemon=True)
    thread.start()

    # Handle Ctrl+C
    original_sigint = signal.getsignal(signal.SIGINT)

    def handle_sigint(signum, frame):
        stop_event.set()

    signal.signal(signal.SIGINT, handle_sigint)

    try:
        with Live(
            state["panel"],
            console=console,
            refresh_per_second=1,
            screen=True,
        ) as live:
            while not stop_event.is_set():
                if state["panel"]:
                    live.update(state["panel"])
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        signal.signal(signal.SIGINT, original_sigint)
        thread.join(timeout=2)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(argv)

    cmd = args.command
    if cmd == "status":
        _run_oneshot(args)
    elif cmd == "json":
        _run_json(args)
    elif cmd == "daily":
        _run_daily(args)
    elif cmd == "monthly":
        _run_monthly(args)
    else:
        # Default: real-time TUI
        _run_realtime(args)
