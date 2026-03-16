"""Rich terminal UI for Claude usage monitoring."""

from __future__ import annotations

from datetime import datetime, timezone

from rich.console import Console, Group
from rich.panel import Panel
from rich.progress_bar import ProgressBar
from rich.table import Table
from rich.text import Text

from claude_usage.models import SessionSummary
from claude_usage.utils import (
    format_cost,
    format_duration,
    format_time,
    format_tokens,
    model_display_name,
    now_utc,
)


def _pct_color(pct: float) -> str:
    """Color based on percentage thresholds."""
    if pct > 95:
        return "bold red"
    if pct > 80:
        return "red"
    if pct > 50:
        return "yellow"
    return "green"


def _pct_bar(pct: float, width: int = 35) -> Text:
    """Create a colored progress bar as Text."""
    pct = min(pct, 100.0)
    filled = int(width * pct / 100)
    empty = width - filled
    color = _pct_color(pct)

    bar = Text()
    bar.append("[", style="dim")
    bar.append("\u2593" * filled, style=color)
    bar.append("\u2591" * empty, style="dim")
    bar.append("]", style="dim")
    bar.append(f" {pct:.0f}%", style=color)
    return bar


def build_realtime_display(summary: SessionSummary, tz_name: str) -> Panel:
    """Build the real-time monitoring panel."""
    block = summary.block
    plan = summary.plan
    now = now_utc()

    lines: list[Text | str] = []

    if not block:
        lines.append(Text("No active session", style="dim italic"))
        lines.append("")
        lines.append(Text("Waiting for Claude Code usage...", style="dim"))
        return Panel(
            Group(*lines),
            title=f"[bold]Claude Usage Monitor[/bold] \u2022 {plan.name} \u2022 {format_time(now, tz_name)}",
            border_style="blue",
            padding=(1, 2),
        )

    burn = summary.burn_rate
    proj = summary.projection
    remaining = summary.remaining_minutes

    # Session time line
    start_str = format_time(block.start_time, tz_name)
    end_str = format_time(block.end_time, tz_name)
    total_min = (block.end_time - block.start_time).total_seconds() / 60
    elapsed_min = min((now - block.start_time).total_seconds() / 60, total_min)

    lines.append(Text.assemble(
        ("Session: ", "bold"),
        (f"{start_str} \u2192 {end_str}", ""),
        (f"  ({format_duration(elapsed_min)} / {format_duration(total_min)})", "dim"),
    ))
    lines.append(_pct_bar(summary.time_pct))
    lines.append("")

    # Tokens (usage = input+output, cache shown separately)
    cache_total = block.cache_creation_tokens + block.cache_read_tokens
    lines.append(Text.assemble(
        ("Tokens:  ", "bold"),
        (f"{format_tokens(block.usage_tokens)}", _pct_color(summary.token_pct)),
        (f" / {format_tokens(plan.token_limit)}", "dim"),
        (f"  (+{format_tokens(cache_total)} cache)", "dim italic"),
    ))
    lines.append(_pct_bar(summary.token_pct))
    lines.append("")

    # Cost
    lines.append(Text.assemble(
        ("Cost:    ", "bold"),
        (f"{format_cost(block.cost_usd)}", _pct_color(summary.cost_pct)),
        (f" / {format_cost(plan.cost_limit)}", "dim"),
    ))
    lines.append(_pct_bar(summary.cost_pct))
    lines.append("")

    # Messages
    lines.append(Text.assemble(
        ("Messages:", "bold"),
        (f" {block.messages_count:,}", _pct_color(summary.message_pct)),
        (f" / {plan.messages_limit:,}", "dim"),
    ))
    lines.append(_pct_bar(summary.message_pct))
    lines.append("")

    # Burn rate & projection
    burn_line = Text.assemble(
        ("Burn Rate: ", "bold"),
        (f"{burn.tokens_per_minute:.0f} tok/min", "cyan"),
        (" \u2502 ", "dim"),
        (f"{format_cost(burn.cost_per_hour)}/hr", "cyan"),
        (" \u2502 Resets ", "dim"),
        (end_str, ""),
    )
    lines.append(burn_line)

    if proj.projected_tokens > 0:
        proj_color = _pct_color(proj.projected_tokens / plan.token_limit * 100)
        proj_cost_color = _pct_color(proj.projected_cost / plan.cost_limit * 100)
        proj_line = Text.assemble(
            ("Projected: ", "bold"),
            (f"{format_tokens(proj.projected_tokens)} tokens", proj_color),
            (" \u2502 ", "dim"),
            (f"{format_cost(proj.projected_cost)} by session end", proj_cost_color),
        )
        lines.append(proj_line)

    lines.append("")

    # Model breakdown table
    if block.per_model:
        model_table = Table(
            title="Model Breakdown",
            show_header=True,
            header_style="bold",
            box=None,
            padding=(0, 1),
            title_style="bold dim",
        )
        model_table.add_column("Model", style="cyan")
        model_table.add_column("In", justify="right")
        model_table.add_column("Out", justify="right")
        model_table.add_column("Cache", justify="right")
        model_table.add_column("Cost", justify="right")
        model_table.add_column("Msgs", justify="right")

        for model_name, stats in sorted(block.per_model.items()):
            cache_total = stats.cache_creation_tokens + stats.cache_read_tokens
            model_table.add_row(
                model_display_name(model_name),
                format_tokens(stats.input_tokens),
                format_tokens(stats.output_tokens),
                format_tokens(cache_total),
                format_cost(stats.cost_usd),
                str(stats.entries_count),
            )

        lines.append(model_table)

    # Border color based on worst metric
    worst = max(summary.token_pct, summary.cost_pct)
    if worst > 95:
        border = "bold red"
    elif worst > 80:
        border = "red"
    elif worst > 50:
        border = "yellow"
    else:
        border = "green"

    return Panel(
        Group(*lines),
        title=f"[bold]Claude Usage Monitor[/bold] \u2022 {plan.name} \u2022 {format_time(now, tz_name)}",
        border_style=border,
        padding=(1, 2),
    )


def build_daily_table(periods: list[dict], tz_name: str) -> Table:
    """Build a daily aggregation table."""
    table = Table(
        title=f"Daily Usage ({tz_name})",
        show_header=True,
        header_style="bold",
    )
    table.add_column("Date", style="cyan")
    table.add_column("Models")
    table.add_column("Input", justify="right")
    table.add_column("Output", justify="right")
    table.add_column("Cache", justify="right")
    table.add_column("Total", justify="right", style="bold")
    table.add_column("Cost", justify="right", style="bold")
    table.add_column("Msgs", justify="right")

    total_in = total_out = total_cache = total_total = total_count = 0
    total_cost = 0.0

    for p in periods:
        cache = p["cache_creation_tokens"] + p["cache_read_tokens"]
        total = p["total_tokens"]
        models_str = ", ".join(model_display_name(m) for m in p["models"])

        table.add_row(
            p["period"],
            models_str,
            format_tokens(p["input_tokens"]),
            format_tokens(p["output_tokens"]),
            format_tokens(cache),
            format_tokens(total),
            format_cost(p["cost"]),
            str(p["count"]),
        )

        total_in += p["input_tokens"]
        total_out += p["output_tokens"]
        total_cache += cache
        total_total += total
        total_cost += p["cost"]
        total_count += p["count"]

    table.add_section()
    table.add_row(
        "TOTAL",
        "",
        format_tokens(total_in),
        format_tokens(total_out),
        format_tokens(total_cache),
        format_tokens(total_total),
        format_cost(total_cost),
        str(total_count),
        style="bold",
    )

    return table


def build_monthly_table(periods: list[dict], tz_name: str) -> Table:
    """Build a monthly aggregation table."""
    table = Table(
        title=f"Monthly Usage ({tz_name})",
        show_header=True,
        header_style="bold",
    )
    table.add_column("Month", style="cyan")
    table.add_column("Models")
    table.add_column("Input", justify="right")
    table.add_column("Output", justify="right")
    table.add_column("Cache", justify="right")
    table.add_column("Total", justify="right", style="bold")
    table.add_column("Cost", justify="right", style="bold")
    table.add_column("Msgs", justify="right")

    total_in = total_out = total_cache = total_total = total_count = 0
    total_cost = 0.0

    for p in periods:
        cache = p["cache_creation_tokens"] + p["cache_read_tokens"]
        total = p["total_tokens"]
        models_str = ", ".join(model_display_name(m) for m in p["models"])

        table.add_row(
            p["period"],
            models_str,
            format_tokens(p["input_tokens"]),
            format_tokens(p["output_tokens"]),
            format_tokens(cache),
            format_tokens(total),
            format_cost(p["cost"]),
            str(p["count"]),
        )

        total_in += p["input_tokens"]
        total_out += p["output_tokens"]
        total_cache += cache
        total_total += total
        total_cost += p["cost"]
        total_count += p["count"]

    table.add_section()
    table.add_row(
        "TOTAL",
        "",
        format_tokens(total_in),
        format_tokens(total_out),
        format_tokens(total_cache),
        format_tokens(total_total),
        format_cost(total_cost),
        str(total_count),
        style="bold",
    )

    return table


def build_status_text(summary: SessionSummary, tz_name: str) -> str:
    """One-line status for notifications / CLI output."""
    block = summary.block
    if not block:
        return "No active session"

    return (
        f"Tokens: {format_tokens(block.usage_tokens)}/{format_tokens(summary.plan.token_limit)} "
        f"({summary.token_pct:.0f}%) | "
        f"Cost: {format_cost(block.cost_usd)}/{format_cost(summary.plan.cost_limit)} "
        f"({summary.cost_pct:.0f}%) | "
        f"Msgs: {block.messages_count}/{summary.plan.messages_limit} | "
        f"Burn: {summary.burn_rate.tokens_per_minute:.0f} tok/min | "
        f"Resets: {format_time(block.end_time, tz_name)}"
    )


def build_json_output(summary: SessionSummary, tz_name: str) -> dict:
    """Structured JSON output for programmatic consumption."""
    block = summary.block
    if not block:
        return {"active": False, "plan": summary.plan.name}

    return {
        "active": True,
        "plan": summary.plan.name,
        "session": {
            "start": block.start_time.isoformat(),
            "end": block.end_time.isoformat(),
            "elapsed_pct": round(summary.time_pct, 1),
            "remaining_minutes": round(summary.remaining_minutes, 0),
        },
        "tokens": {
            "usage": block.usage_tokens,
            "total": block.total_tokens,
            "limit": summary.plan.token_limit,
            "pct": round(summary.token_pct, 1),
            "input": block.input_tokens,
            "output": block.output_tokens,
            "cache_creation": block.cache_creation_tokens,
            "cache_read": block.cache_read_tokens,
        },
        "cost": {
            "current": round(block.cost_usd, 2),
            "limit": summary.plan.cost_limit,
            "pct": round(summary.cost_pct, 1),
        },
        "messages": {
            "current": block.messages_count,
            "limit": summary.plan.messages_limit,
            "pct": round(summary.message_pct, 1),
        },
        "burn_rate": {
            "tokens_per_minute": round(summary.burn_rate.tokens_per_minute, 1),
            "cost_per_hour": round(summary.burn_rate.cost_per_hour, 2),
        },
        "projection": {
            "tokens": summary.projection.projected_tokens,
            "cost": round(summary.projection.projected_cost, 2),
        },
        "p90_limit": summary.p90_limit,
        "per_model": {
            model: {
                "input": s.input_tokens,
                "output": s.output_tokens,
                "cache": s.cache_creation_tokens + s.cache_read_tokens,
                "cost": round(s.cost_usd, 4),
                "messages": s.entries_count,
            }
            for model, s in block.per_model.items()
        },
        "reset_time": format_time(block.end_time, tz_name),
    }
