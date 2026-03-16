"""Session analysis: blocks, burn rate, projections, P90."""

from __future__ import annotations

import statistics
from datetime import datetime, timedelta, timezone
from typing import Any

from claude_usage.models import (
    BurnRate,
    ModelStats,
    PlanLimits,
    Projection,
    SessionBlock,
    SessionSummary,
    UsageEntry,
)
from claude_usage.utils import normalize_model_name

SESSION_HOURS = 5
SESSION_DURATION = timedelta(hours=SESSION_HOURS)

# Common Claude token limits for P90 detection
COMMON_LIMITS = [19_000, 45_000, 88_000, 220_000, 880_000]
LIMIT_THRESHOLD = 0.95
DEFAULT_MIN_LIMIT = 88_000  # Max5 default


def build_session_blocks(entries: list[UsageEntry]) -> list[SessionBlock]:
    """Group entries into 5-hour session windows."""
    if not entries:
        return []

    blocks: list[SessionBlock] = []
    current: SessionBlock | None = None

    for entry in entries:
        if current is None or _should_new_block(current, entry):
            if current:
                _finalize(current)
                blocks.append(current)
                # Check for gap
                gap = _check_gap(current, entry)
                if gap:
                    blocks.append(gap)
            current = _create_block(entry)
        _add_entry(current, entry)

    if current:
        _finalize(current)
        blocks.append(current)

    # Mark active blocks
    now = datetime.now(timezone.utc)
    for b in blocks:
        if not b.is_gap and b.end_time > now:
            b.is_active = True

    return blocks


def _should_new_block(block: SessionBlock, entry: UsageEntry) -> bool:
    """True if entry should start a new block."""
    if entry.timestamp >= block.end_time:
        return True
    if block.entries:
        gap = entry.timestamp - block.entries[-1].timestamp
        if gap >= SESSION_DURATION:
            return True
    return False


def _create_block(entry: UsageEntry) -> SessionBlock:
    """Create new block with start time rounded to nearest hour."""
    start = entry.timestamp.astimezone(timezone.utc).replace(
        minute=0, second=0, microsecond=0
    )
    return SessionBlock(
        id=start.isoformat(),
        start_time=start,
        end_time=start + SESSION_DURATION,
    )


def _add_entry(block: SessionBlock, entry: UsageEntry) -> None:
    """Add entry to block, updating aggregates."""
    block.entries.append(entry)

    block.input_tokens += entry.input_tokens
    block.output_tokens += entry.output_tokens
    block.cache_creation_tokens += entry.cache_creation_tokens
    block.cache_read_tokens += entry.cache_read_tokens
    block.cost_usd += entry.cost_usd
    block.messages_count += 1

    # Per-model stats
    model = normalize_model_name(entry.model) if entry.model != "unknown" else "unknown"
    if model not in block.per_model:
        block.per_model[model] = ModelStats()
    ms = block.per_model[model]
    ms.input_tokens += entry.input_tokens
    ms.output_tokens += entry.output_tokens
    ms.cache_creation_tokens += entry.cache_creation_tokens
    ms.cache_read_tokens += entry.cache_read_tokens
    ms.cost_usd += entry.cost_usd
    ms.entries_count += 1


def _finalize(block: SessionBlock) -> None:
    """Set actual_end_time from last entry."""
    if block.entries:
        block.actual_end_time = block.entries[-1].timestamp


def _check_gap(last: SessionBlock, next_entry: UsageEntry) -> SessionBlock | None:
    """Create gap block if inactivity >= session duration."""
    if not last.actual_end_time:
        return None
    gap = next_entry.timestamp - last.actual_end_time
    if gap >= SESSION_DURATION:
        return SessionBlock(
            id=f"gap-{last.actual_end_time.isoformat()}",
            start_time=last.actual_end_time,
            end_time=next_entry.timestamp,
            is_gap=True,
        )
    return None


# --- Burn Rate ---


def calculate_burn_rate(block: SessionBlock) -> BurnRate:
    """Calculate consumption rate for an active block (usage tokens only)."""
    if not block.is_active or block.duration_minutes < 1 or block.usage_tokens == 0:
        return BurnRate()

    tpm = block.usage_tokens / block.duration_minutes
    cph = (block.cost_usd / block.duration_minutes) * 60 if block.duration_minutes > 0 else 0
    return BurnRate(tokens_per_minute=tpm, cost_per_hour=cph)


def calculate_projection(block: SessionBlock, burn: BurnRate) -> Projection:
    """Project total usage at current burn rate until session end."""
    if burn.tokens_per_minute == 0:
        return Projection()

    now = datetime.now(timezone.utc)
    remaining_sec = max(0, (block.end_time - now).total_seconds())
    remaining_min = remaining_sec / 60
    remaining_hr = remaining_min / 60

    return Projection(
        projected_tokens=int(block.usage_tokens + burn.tokens_per_minute * remaining_min),
        projected_cost=round(block.cost_usd + burn.cost_per_hour * remaining_hr, 2),
        remaining_minutes=remaining_min,
    )


# --- P90 ---


def calculate_p90_limit(blocks: list[SessionBlock]) -> int:
    """Calculate P90 token limit from completed sessions.

    Looks for sessions that hit common limits, falls back to all completed.
    """
    completed = [
        b.usage_tokens
        for b in blocks
        if not b.is_gap and not b.is_active and b.usage_tokens > 0
    ]

    if not completed:
        return DEFAULT_MIN_LIMIT

    # Sessions that hit a common limit
    hits = [
        t for t in completed
        if any(t >= limit * LIMIT_THRESHOLD for limit in COMMON_LIMITS)
    ]

    values = hits if hits else completed

    if len(values) < 2:
        return max(values[0], DEFAULT_MIN_LIMIT)

    p90 = statistics.quantiles(values, n=10)[8]
    return max(int(p90), DEFAULT_MIN_LIMIT)


# --- Aggregation ---


def aggregate_daily(entries: list[UsageEntry], tz_name: str) -> list[dict[str, Any]]:
    """Group entries by date in the given timezone."""
    return _aggregate(entries, tz_name, lambda dt: dt.strftime("%Y-%m-%d"))


def aggregate_monthly(entries: list[UsageEntry], tz_name: str) -> list[dict[str, Any]]:
    """Group entries by month in the given timezone."""
    return _aggregate(entries, tz_name, lambda dt: dt.strftime("%Y-%m"))


def _aggregate(
    entries: list[UsageEntry], tz_name: str, key_fn: Any
) -> list[dict[str, Any]]:
    """Generic aggregation by a date key function."""
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(tz_name)
    periods: dict[str, dict[str, Any]] = {}

    for e in entries:
        local = e.timestamp.astimezone(tz)
        key = key_fn(local)
        if key not in periods:
            periods[key] = {
                "period": key,
                "input_tokens": 0,
                "output_tokens": 0,
                "cache_creation_tokens": 0,
                "cache_read_tokens": 0,
                "cost": 0.0,
                "count": 0,
                "models": set(),
                "model_breakdown": {},
            }
        p = periods[key]
        p["input_tokens"] += e.input_tokens
        p["output_tokens"] += e.output_tokens
        p["cache_creation_tokens"] += e.cache_creation_tokens
        p["cache_read_tokens"] += e.cache_read_tokens
        p["cost"] += e.cost_usd
        p["count"] += 1

        model = normalize_model_name(e.model) if e.model else "unknown"
        p["models"].add(model)
        if model not in p["model_breakdown"]:
            p["model_breakdown"][model] = {"input": 0, "output": 0, "cost": 0.0}
        mb = p["model_breakdown"][model]
        mb["input"] += e.input_tokens
        mb["output"] += e.output_tokens
        mb["cost"] += e.cost_usd

    # Convert sets to lists for JSON serialization
    result = []
    for key in sorted(periods.keys()):
        p = periods[key]
        p["models"] = sorted(p["models"])
        p["total_tokens"] = (
            p["input_tokens"] + p["output_tokens"]
            + p["cache_creation_tokens"] + p["cache_read_tokens"]
        )
        result.append(p)

    return result


# --- Full Analysis ---


def analyze(entries: list[UsageEntry], plan: PlanLimits) -> SessionSummary:
    """Full analysis: build blocks, find active, calculate metrics."""
    blocks = build_session_blocks(entries)
    active = next((b for b in reversed(blocks) if b.is_active), None)

    burn = calculate_burn_rate(active) if active else BurnRate()
    proj = calculate_projection(active, burn) if active else Projection()
    p90 = calculate_p90_limit(blocks)

    return SessionSummary(
        block=active,
        plan=plan,
        burn_rate=burn,
        projection=proj,
        p90_limit=p90,
        all_blocks=blocks,
    )
