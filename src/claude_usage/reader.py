"""JSONL discovery, parsing, and deduplication."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from claude_usage.models import UsageEntry
from claude_usage.pricing import calculate_cost

logger = logging.getLogger(__name__)

# Directories where Claude Code stores conversation data
DATA_DIRS = [
    Path.home() / ".claude" / "projects",
    Path.home() / ".config" / "claude" / "projects",
]


def _find_jsonl_files() -> list[Path]:
    """Find all .jsonl files across known data directories."""
    files: list[Path] = []
    for d in DATA_DIRS:
        if d.exists():
            files.extend(d.rglob("*.jsonl"))
    return files


def _parse_timestamp(value: str | int | float | None) -> datetime | None:
    """Parse timestamp from ISO-8601 string or unix timestamp."""
    if value is None:
        return None
    try:
        if isinstance(value, str):
            if value.endswith("Z"):
                value = value[:-1] + "+00:00"
            dt = datetime.fromisoformat(value)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value, tz=timezone.utc)
    except (ValueError, OSError):
        pass
    return None


def _extract_tokens(data: dict[str, Any]) -> dict[str, int] | None:
    """Extract token counts from a JSONL entry.

    Checks multiple nested paths: message.usage, usage, top-level.
    Returns None if no valid tokens found.
    """
    sources: list[dict[str, Any]] = []

    # Prioritize based on entry type
    is_assistant = data.get("type") == "assistant"
    msg = data.get("message", {})
    if isinstance(msg, dict) and "usage" in msg:
        sources.append(msg["usage"])
    if "usage" in data:
        sources.append(data["usage"])
    sources.append(data)

    for src in sources:
        if not isinstance(src, dict):
            continue

        input_t = (
            src.get("input_tokens", 0)
            or src.get("inputTokens", 0)
            or src.get("prompt_tokens", 0)
            or 0
        )
        output_t = (
            src.get("output_tokens", 0)
            or src.get("outputTokens", 0)
            or src.get("completion_tokens", 0)
            or 0
        )
        cache_create = (
            src.get("cache_creation_tokens", 0)
            or src.get("cache_creation_input_tokens", 0)
            or src.get("cacheCreationInputTokens", 0)
            or 0
        )
        cache_read = (
            src.get("cache_read_input_tokens", 0)
            or src.get("cache_read_tokens", 0)
            or src.get("cacheReadInputTokens", 0)
            or 0
        )

        if input_t > 0 or output_t > 0:
            return {
                "input_tokens": int(input_t),
                "output_tokens": int(output_t),
                "cache_creation_tokens": int(cache_create),
                "cache_read_tokens": int(cache_read),
            }

    return None


def _extract_model(data: dict[str, Any]) -> str:
    """Extract model name from entry, checking multiple locations."""
    msg = data.get("message", {})
    if isinstance(msg, dict):
        m = msg.get("model")
        if m:
            return m
    for key in ("model", "Model"):
        m = data.get(key)
        if m and isinstance(m, str):
            return m
    return "unknown"


def _create_dedup_key(data: dict[str, Any]) -> str | None:
    """Create dedup key from message_id + request_id."""
    msg = data.get("message", {})
    message_id = data.get("message_id") or (
        msg.get("id") if isinstance(msg, dict) else None
    )
    request_id = data.get("requestId") or data.get("request_id")
    if message_id and request_id:
        return f"{message_id}:{request_id}"
    return None


def load_entries(hours_back: int = 192) -> list[UsageEntry]:
    """Load, parse, deduplicate, and sort usage entries from JSONL files.

    Args:
        hours_back: Only include entries from the last N hours (default 8 days).

    Returns:
        Sorted list of UsageEntry objects.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours_back)
    jsonl_files = _find_jsonl_files()

    entries: list[UsageEntry] = []
    seen: set[str] = set()

    for fpath in jsonl_files:
        try:
            with open(fpath, encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    # Timestamp check
                    ts = _parse_timestamp(data.get("timestamp"))
                    if not ts or ts < cutoff:
                        continue

                    # Dedup check
                    dedup_key = _create_dedup_key(data)
                    if dedup_key:
                        if dedup_key in seen:
                            continue
                        seen.add(dedup_key)

                    # Token extraction
                    tokens = _extract_tokens(data)
                    if not tokens:
                        continue

                    model = _extract_model(data)
                    cost = calculate_cost(
                        model,
                        tokens["input_tokens"],
                        tokens["output_tokens"],
                        tokens["cache_creation_tokens"],
                        tokens["cache_read_tokens"],
                    )

                    # Use costUSD from data if available
                    raw_cost = data.get("costUSD") or data.get("cost_usd") or data.get("cost")
                    if raw_cost is not None:
                        try:
                            cost = float(raw_cost)
                        except (ValueError, TypeError):
                            pass

                    msg = data.get("message", {})
                    message_id = data.get("message_id") or (
                        msg.get("id") if isinstance(msg, dict) else ""
                    ) or ""
                    request_id = data.get("request_id") or data.get("requestId") or ""

                    entries.append(UsageEntry(
                        timestamp=ts,
                        model=model,
                        input_tokens=tokens["input_tokens"],
                        output_tokens=tokens["output_tokens"],
                        cache_creation_tokens=tokens["cache_creation_tokens"],
                        cache_read_tokens=tokens["cache_read_tokens"],
                        cost_usd=cost,
                        message_id=message_id,
                        request_id=request_id,
                    ))
        except Exception:
            logger.debug("Failed to read %s", fpath, exc_info=True)

    entries.sort(key=lambda e: e.timestamp)
    logger.info("Loaded %d entries from %d files", len(entries), len(jsonl_files))
    return entries
