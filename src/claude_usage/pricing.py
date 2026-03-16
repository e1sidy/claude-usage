"""Model pricing and cost calculation."""

from __future__ import annotations

from claude_usage.utils import normalize_model_name

# Per-million-token rates
PRICING: dict[str, dict[str, float]] = {
    "opus": {
        "input": 15.0,
        "output": 75.0,
        "cache_creation": 18.75,
        "cache_read": 1.5,
    },
    "sonnet": {
        "input": 3.0,
        "output": 15.0,
        "cache_creation": 3.75,
        "cache_read": 0.3,
    },
    "haiku": {
        "input": 0.25,
        "output": 1.25,
        "cache_creation": 0.30,
        "cache_read": 0.03,
    },
}


def _get_tier(model: str) -> str:
    """Map normalized model name to pricing tier."""
    ml = model.lower()
    if "opus" in ml:
        return "opus"
    if "haiku" in ml:
        return "haiku"
    return "sonnet"  # default


def calculate_cost(
    model: str,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cache_creation_tokens: int = 0,
    cache_read_tokens: int = 0,
) -> float:
    """Calculate cost in USD for the given token counts and model."""
    normalized = normalize_model_name(model)
    tier = _get_tier(normalized)
    rates = PRICING[tier]

    cost = (
        (input_tokens / 1_000_000) * rates["input"]
        + (output_tokens / 1_000_000) * rates["output"]
        + (cache_creation_tokens / 1_000_000) * rates["cache_creation"]
        + (cache_read_tokens / 1_000_000) * rates["cache_read"]
    )
    return round(cost, 6)
