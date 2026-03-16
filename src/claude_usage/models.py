"""Data structures for Claude usage tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class UsageEntry:
    """Single usage record parsed from a JSONL line."""

    timestamp: datetime
    model: str
    input_tokens: int
    output_tokens: int
    cache_creation_tokens: int = 0
    cache_read_tokens: int = 0
    cost_usd: float = 0.0
    message_id: str = ""
    request_id: str = ""

    @property
    def total_tokens(self) -> int:
        """All tokens including cache (for cost tracking)."""
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_creation_tokens
            + self.cache_read_tokens
        )

    @property
    def usage_tokens(self) -> int:
        """Input + output only (for limit comparison)."""
        return self.input_tokens + self.output_tokens


@dataclass
class ModelStats:
    """Per-model token/cost aggregation."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_tokens: int = 0
    cache_read_tokens: int = 0
    cost_usd: float = 0.0
    entries_count: int = 0

    @property
    def total_tokens(self) -> int:
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_creation_tokens
            + self.cache_read_tokens
        )


@dataclass
class SessionBlock:
    """A 5-hour session window with aggregated usage."""

    id: str
    start_time: datetime
    end_time: datetime
    entries: list[UsageEntry] = field(default_factory=list)
    is_active: bool = False
    is_gap: bool = False
    per_model: dict[str, ModelStats] = field(default_factory=dict)

    # Aggregated
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_tokens: int = 0
    cache_read_tokens: int = 0
    cost_usd: float = 0.0
    messages_count: int = 0
    actual_end_time: datetime | None = None

    @property
    def total_tokens(self) -> int:
        """All tokens including cache (for cost/info)."""
        return (
            self.input_tokens
            + self.output_tokens
            + self.cache_creation_tokens
            + self.cache_read_tokens
        )

    @property
    def usage_tokens(self) -> int:
        """Input + output only (for limit comparison)."""
        return self.input_tokens + self.output_tokens

    @property
    def duration_minutes(self) -> float:
        end = self.actual_end_time or self.end_time
        return max((end - self.start_time).total_seconds() / 60, 1.0)


@dataclass
class BurnRate:
    """Current consumption rate."""

    tokens_per_minute: float = 0.0
    cost_per_hour: float = 0.0


@dataclass
class Projection:
    """Projected usage at current burn rate."""

    projected_tokens: int = 0
    projected_cost: float = 0.0
    remaining_minutes: float = 0.0


@dataclass
class PlanLimits:
    """Plan-specific limits."""

    name: str
    token_limit: int
    cost_limit: float
    messages_limit: int
    session_hours: int = 5

    @staticmethod
    def max5() -> PlanLimits:
        return PlanLimits("Max5", 88_000, 35.0, 1000)

    @staticmethod
    def max20() -> PlanLimits:
        return PlanLimits("Max20", 880_000, 100.0, 4000)

    @staticmethod
    def pro() -> PlanLimits:
        return PlanLimits("Pro", 45_000, 18.0, 500)


@dataclass
class SessionSummary:
    """Complete analysis of current session for display/notifications."""

    block: SessionBlock | None
    plan: PlanLimits
    burn_rate: BurnRate
    projection: Projection
    p90_limit: int
    all_blocks: list[SessionBlock] = field(default_factory=list)

    @property
    def token_pct(self) -> float:
        if not self.block:
            return 0.0
        return (self.block.usage_tokens / self.plan.token_limit * 100) if self.plan.token_limit else 0.0

    @property
    def cost_pct(self) -> float:
        if not self.block:
            return 0.0
        return (self.block.cost_usd / self.plan.cost_limit * 100) if self.plan.cost_limit else 0.0

    @property
    def message_pct(self) -> float:
        if not self.block:
            return 0.0
        return (self.block.messages_count / self.plan.messages_limit * 100) if self.plan.messages_limit else 0.0

    @property
    def time_pct(self) -> float:
        if not self.block:
            return 0.0
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        total = (self.block.end_time - self.block.start_time).total_seconds()
        elapsed = (now - self.block.start_time).total_seconds()
        elapsed = max(0, min(elapsed, total))
        return (elapsed / total * 100) if total else 0.0

    @property
    def remaining_minutes(self) -> float:
        if not self.block:
            return 0.0
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        remaining = (self.block.end_time - now).total_seconds() / 60
        return max(0, remaining)
