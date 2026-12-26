"""Central Groq pricing table - the only place cost arithmetic gets its rates from.

Groq returns token counts but not cost, so cost is always an estimate: real tokens
multiplied by the list price below.
"""
from __future__ import annotations

PRICING_SOURCE_NOTE = (
    "Estimated: token counts come from Groq's API responses, multiplied by list prices read from "
    "console.groq.com/docs/models on 2026-12-25. Free-tier usage is not actually billed."
)

# USD per 1,000,000 tokens: (input, output). Only models whose price was checked are listed.
PRICING_USD_PER_MILLION_TOKENS: dict[str, tuple[float, float]] = {
    "openai/gpt-oss-120b": (0.33, 0.71),
    "openai/gpt-oss-20b": (0.17, 0.36),
    "qwen/qwen3.8-27b": (0.80, 4.00),
}


def format_usage(input_tokens: int, output_tokens: int, cost_usd: float | None) -> str:
    cost = "cost unknown (no price for this model)" if cost_usd is None else f"estimated ${cost_usd:.4f}"
    return f"{input_tokens + output_tokens:,} tokens ({input_tokens:,} in, {output_tokens:,} out), {cost}"


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float | None:
    """None when the model has no configured price - an unknown cost is not a zero or a guess."""
    price = PRICING_USD_PER_MILLION_TOKENS.get(model)
    if price is None:
        return None
    return round((input_tokens * price[0] + output_tokens * price[1]) / 1_000_000, 6)
