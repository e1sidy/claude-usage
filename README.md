# claude-usage

A lightweight, standalone CLI tool to monitor your Claude Code token usage, costs, and session limits in real-time.

Built for **Claude Max** plans (Max5, Max20, Pro) — reads Claude's native JSONL data directly, no dependencies on `ccusage` or any npm tools.

![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

## Features

- **Real-time TUI** — Rich terminal dashboard with auto-refresh, progress bars, color-coded thresholds
- **Smart notifications** — macOS alerts for spare capacity, approaching limits, session ending
- **Session tracking** — 5-hour window detection, burn rate, projected usage
- **Per-model breakdown** — Token and cost split across Opus, Sonnet, Haiku
- **Multiple views** — Real-time, daily, monthly, JSON, one-shot status
- **Zero config** — Reads directly from `~/.claude/projects/`, works out of the box
- **Minimal deps** — Only requires `rich` (no numpy, pydantic, pytz)

## Installation

### From source (recommended)

```bash
git clone https://github.com/e1sidy/claude-usage.git
cd claude-usage
pip install -e .
```

### Verify

```bash
claude-usage status
```

## Usage

### Real-time Dashboard (default)

```bash
claude-usage
```

Launches a full-screen Rich TUI that auto-refreshes every 10 seconds. Press `Ctrl+C` to exit.

```
╭─ Claude Usage Monitor • Max5 • 2:35 PM IST ──────────────╮
│                                                            │
│  Session: 2:00 PM → 7:00 PM IST  (2h 35m / 5h 00m)      │
│  [▓▓▓▓▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░]  52%                │
│                                                            │
│  Tokens:  45.2K / 88.0K  (+8.5M cache)                   │
│  [▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░]  51%                │
│                                                            │
│  Cost:    $12.45 / $35.00                                 │
│  [▓▓▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░]  36%                │
│                                                            │
│  Messages: 145 / 1,000                                     │
│  [▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░░░░░░]  15%                 │
│                                                            │
│  Burn Rate: 290 tok/min │ $4.80/hr │ Resets 7:00 PM IST  │
│  Projected: 72.1K tokens │ $28.80 by session end          │
│                                                            │
│   Model Breakdown                                          │
│   Model      In     Out    Cache   Cost    Msgs            │
│   Opus 4     5.1K   15.2K  2.1K   $4.25    42             │
│   Sonnet 4   12.3K  28.1K  4.8K   $8.20    103            │
╰────────────────────────────────────────────────────────────╯
```

### One-shot Status

```bash
claude-usage status
# Tokens: 55.0K/88.0K (63%) | Cost: $24.34/$35.00 (70%) | Msgs: 296/1000 | Burn: 243 tok/min | Resets: 11:30 AM IST
```

### Daily / Monthly Tables

```bash
claude-usage daily
claude-usage daily --hours 72      # last 3 days
claude-usage monthly --hours 720   # last 30 days
```

### JSON Output

```bash
claude-usage json
```

Returns structured JSON — useful for scripting or integration with other tools:

```json
{
  "active": true,
  "plan": "Max5",
  "session": {
    "start": "2026-03-10T01:00:00+00:00",
    "end": "2026-03-10T06:00:00+00:00",
    "elapsed_pct": 62.4,
    "remaining_minutes": 113
  },
  "tokens": {
    "usage": 54869,
    "limit": 88000,
    "pct": 62.4,
    "input": 12110,
    "output": 42759
  },
  "cost": { "current": 22.47, "limit": 35.0, "pct": 64.2 },
  "burn_rate": { "tokens_per_minute": 244.2, "cost_per_hour": 6.0 },
  "projection": { "tokens": 73232, "cost": 29.99 }
}
```

### macOS Notifications

```bash
claude-usage status --notify
```

Sends a smart macOS notification based on session state:

| Condition | Alert |
|-----------|-------|
| >60% time, <40% usage | "Spare capacity! Spin up tasks" |
| Normal pace | "On track" |
| >80% of limit | "Approaching limit, slow down" |
| <60 min remaining | "Session ending soon" |
| >95% of limit | "Near limit, session may throttle" |

Notifications have a 30-minute cooldown per alert type.

## Options

| Flag | Default | Description |
|------|---------|-------------|
| `--hours N` | `192` (8 days) | Lookback period for data |
| `--plan {max5,max20,pro}` | `max5` | Plan type for limits |
| `--refresh N` | `10` | Data refresh interval (seconds) |
| `--timezone TZ` | `Asia/Kolkata` | Display timezone |
| `--notify` | off | Send macOS notification |

Options work with all subcommands:

```bash
claude-usage --plan max20 status
claude-usage daily --hours 48 --timezone US/Eastern
claude-usage --refresh 5 --notify
```

## Periodic Notifications (LaunchAgent)

Run notifications every 15 minutes automatically:

```bash
# Copy plist
cp launchagent/com.claude-usage.notify.plist ~/Library/LaunchAgents/

# Edit the plist to match your Python path if needed
# Default: /Users/sanchitjaiswal/.pyenv/versions/3.12.6/bin/python3

# Load
launchctl load ~/Library/LaunchAgents/com.claude-usage.notify.plist

# To unload
launchctl unload ~/Library/LaunchAgents/com.claude-usage.notify.plist
```

## Plan Limits

| Plan | Token Limit | Cost Limit | Messages |
|------|-------------|------------|----------|
| Max5 | 88,000 | $35.00 | 1,000 |
| Max20 | 880,000 | $100.00 | 4,000 |
| Pro | 45,000 | $18.00 | 500 |

Token limit tracks **input + output tokens only** — cache tokens (which can be 100x larger) are tracked separately and don't count toward session limits.

## How It Works

1. **Reads** `.jsonl` files from `~/.claude/projects/` (Claude Code's native data format)
2. **Deduplicates** entries via `message_id:request_id` hashing
3. **Groups** entries into 5-hour session windows (rounded to nearest hour)
4. **Calculates** burn rate, cost projections, and P90 token limits from historical sessions
5. **Renders** using Rich for the terminal or JSON for programmatic use

## Claude Code Integration

If you use [JEFF](https://github.com/e1sidy/jarvis-ai-assistant) or similar Claude Code setups, add a `/usage` slash command:

```markdown
<!-- .claude/commands/usage.md -->
Show current Claude Code usage for this session.

Run: `claude-usage json`

Parse the JSON output and present a concise summary.
```

Then use `/usage` inside Claude Code to check your session status.

## Requirements

- Python 3.11+
- macOS (for notifications; TUI works on any platform)
- Claude Code (generates the JSONL data)

## License

MIT
