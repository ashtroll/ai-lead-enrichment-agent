from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field


class PageCrawlRecord(BaseModel):
    """One visited (or attempted) URL, kept for transparency/debugging in the UI."""

    url: str
    page_type: str = Field(default="unknown", description="homepage|about|team|contact|pricing|product|other")
    status: str = Field(description="fetched|http_error|timeout|blocked|skipped|no_content")
    http_status_code: int | None = None
    content_chars_extracted: int = 0
    error: str | None = None
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
