"""macOS notifications with smart alerting and cooldown."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

from claude_usage.models import SessionSummary

STATE_FILE = Path.home() / ".claude-usage" / "notification_state.json"
COOLDOWN_SECONDS = 30 * 60  # 30 minutes


def send_notification(title: str, subtitle: str = "", body: str = "", sound: str = "default") -> None:
    """Send a macOS notification via osascript."""
    # Escape double quotes for AppleScript
    title = title.replace('"', '\\"')
    subtitle = subtitle.replace('"', '\\"')
    body = body.replace('"', '\\"')

    script = f'display notification "{body}" with title "{title}"'
    if subtitle:
        script += f' subtitle "{subtitle}"'
    if sound:
        script += f' sound name "{sound}"'

    try:
        subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            timeout=5,
        )
    except (subprocess.TimeoutExpired, FileNotFoundError, OSError):
        pass


def _load_state() -> dict:
    """Load notification cooldown state."""
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text())
        except (json.JSONDecodeError, OSError):
            pass
    return {}


def _save_state(state: dict) -> None:
    """Save notification cooldown state."""
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state))


def _should_notify(alert_type: str) -> bool:
    """Check if we should send this alert type (cooldown)."""
    state = _load_state()
    last = state.get(alert_type, 0)
    return (time.time() - last) >= COOLDOWN_SECONDS


def _mark_notified(alert_type: str) -> None:
    """Record that we sent this alert type."""
    state = _load_state()
    state[alert_type] = time.time()
    _save_state(state)


def smart_notify(summary: SessionSummary, tz_name: str = "Asia/Kolkata") -> None:
    """Send context-aware notification based on session state."""
    from claude_usage.utils import format_cost, format_time, format_tokens

    block = summary.block
    if not block:
        if _should_notify("idle"):
            send_notification(
                "Claude Usage",
                "Idle",
                "No active 5-hour session window",
            )
            _mark_notified("idle")
        return

    tokens_str = format_tokens(block.usage_tokens)
    cost_str = format_cost(block.cost_usd)
    reset_str = format_time(block.end_time, tz_name)
    remaining = summary.remaining_minutes

    # Determine alert type and urgency
    token_pct = summary.token_pct
    cost_pct = summary.cost_pct
    time_pct = summary.time_pct
    burn_str = f"{summary.burn_rate.tokens_per_minute:.0f} tok/min"

    if token_pct > 95 or cost_pct > 95:
        alert_type = "limit_hit"
        sound = "Sosumi"
        msg = "Near limit, session may throttle"
    elif token_pct > 80 or cost_pct > 80:
        alert_type = "approaching"
        sound = "Basso"
        msg = "Approaching limit, slow down"
    elif remaining <= 60:
        alert_type = "ending"
        sound = "default"
        msg = "Session ending soon"
    elif time_pct > 60 and token_pct < 40 and cost_pct < 40:
        alert_type = "spare"
        sound = "Purr"
        msg = "Spare capacity! Spin up tasks"
    else:
        alert_type = "on_track"
        sound = "default"
        msg = "On track"

    if not _should_notify(alert_type):
        return

    token_limit_str = format_tokens(summary.plan.token_limit)
    cost_limit_str = format_cost(summary.plan.cost_limit)

    # Expected burn rate = rate to use full limit evenly over 5h
    total_session_min = (block.end_time - block.start_time).total_seconds() / 60
    expected_tpm = summary.plan.token_limit / total_session_min if total_session_min > 0 else 0
    current_tpm = summary.burn_rate.tokens_per_minute

    title = f"Claude: {tokens_str}/{token_limit_str} ({token_pct:.0f}%) | {remaining / 60:.1f}h left"
    subtitle = f"Cost: {cost_str}/{cost_limit_str} ({cost_pct:.0f}%) | Resets {reset_str}"
    burn_pct = (current_tpm / expected_tpm * 100) if expected_tpm > 0 else 0
    body = f"{msg} | Burn: {burn_pct:.0f}% of expected | Msgs: {block.messages_count}/{summary.plan.messages_limit}"

    send_notification(title, subtitle, body, sound)
    _mark_notified(alert_type)
