from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field


class UsageRecord(BaseModel):
    """One real LLM (or search) API call, used for cost/usage reporting.

    Token counts come from the provider's own response whenever available;
    this module never estimates tokens, only estimates *cost* from real tokens.
    """

    id: str
    job_id: str | None = None
    domain: str | None = None
    provider: str = "groq"
    model: str
    call_type: str = Field(description="extraction|correction|search")
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    estimated_cost_usd: float | None = Field(default=0.0, description="None if the model has no configured price")
    success: bool = True
    error: str | None = None
    latency_ms: int | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
