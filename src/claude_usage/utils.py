"""Utility functions for time formatting and model normalization."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo


def normalize_model_name(model: str) -> str:
    """Normalize model name to canonical form for pricing lookup.

    Maps versioned names like 'claude-opus-4-6' or 'claude-sonnet-4-20250514'
    to base pricing keys.
    """
    if not model:
        return ""

    ml = model.lower()

    # Claude 4.x models - normalize to base name
    if "opus-4" in ml or "opus-4-" in ml:
        return "claude-opus-4"
    if "sonnet-4" in ml or "sonnet-4-" in ml:
        return "claude-sonnet-4"
    if "haiku-4" in ml or "haiku-4-" in ml:
        return "claude-haiku-4"

    # Claude 3.x family
    if "opus" in ml:
        return "claude-3-opus"
    if "sonnet" in ml:
        if "3.5" in ml or "3-5" in ml:
            return "claude-3-5-sonnet"
        return "claude-3-sonnet"
    if "haiku" in ml:
        if "3.5" in ml or "3-5" in ml:
            return "claude-3-5-haiku"
        return "claude-3-haiku"

    return model


def model_display_name(model: str) -> str:
    """Shorten model name for display."""
    ml = model.lower()
    if "opus-4" in ml:
        return "Opus 4"
    if "sonnet-4" in ml:
        return "Sonnet 4"
    if "haiku-4" in ml:
        return "Haiku 4"
    if "opus" in ml:
        return "Opus 3"
    if "3-5-sonnet" in ml or "3.5-sonnet" in ml:
        return "Sonnet 3.5"
    if "sonnet" in ml:
        return "Sonnet 3"
    if "3-5-haiku" in ml or "3.5-haiku" in ml:
        return "Haiku 3.5"
    if "haiku" in ml:
        return "Haiku 3"
    return model[:20]


def format_tokens(n: int) -> str:
    """Format token count for display: 1234 -> '1.2K', 1234567 -> '1.2M'."""
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


def format_cost(cost: float) -> str:
    """Format cost with $ prefix."""
    return f"${cost:.2f}"


def format_duration(minutes: float) -> str:
    """Format minutes as 'Xh Ym'."""
    h = int(minutes // 60)
    m = int(minutes % 60)
    if h > 0:
        return f"{h}h {m:02d}m"
    return f"{m}m"


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def to_tz(dt: datetime, tz_name: str) -> datetime:
    """Convert datetime to the given timezone."""
    return dt.astimezone(ZoneInfo(tz_name))


def format_time(dt: datetime, tz_name: str) -> str:
    """Format datetime as 'HH:MM AM/PM TZ'."""
    local = to_tz(dt, tz_name)
    tz_abbr = local.strftime("%Z")
    return local.strftime(f"%-I:%M %p {tz_abbr}")
