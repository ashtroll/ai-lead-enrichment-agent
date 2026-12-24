"""Structured output schema for a single company's enrichment result.

This is the contract the LLM extraction step must satisfy (validated with
Pydantic regardless of whether the Groq model's JSON-schema mode is used),
and the contract the CLI's output.json and the API both serve.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ProcessingStatus(str, Enum):
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    BLOCKED = "blocked"
    NO_CONTENT = "no_content"


class EvidenceSnippet(BaseModel):
    """Ties an extracted claim back to the page text that supports it."""

    field: str = Field(description="Which output field this evidence supports, e.g. 'overview' or 'leadership[0]'")
    snippet: str = Field(description="Short verbatim excerpt from source content")
    source_url: str = Field(description="URL the snippet was taken from")


class LeadershipMember(BaseModel):
    name: str
    role: str
    linkedin_url: str | None = Field(default=None, description="Only set if explicitly discovered, never guessed")
    source: str = Field(default="first_party", description="'first_party' (company site) or 'external_search'")
    source_url: str | None = None
    corroborating_urls: list[str] = Field(
        default_factory=list, description="Independent sites agreeing with an external_search record"
    )


class CompanyProfile(BaseModel):
    model_config = ConfigDict(use_enum_values=True)

    domain: str
    company_name: str | None = None
    overview: str | None = Field(default=None, description="Concise two-sentence company description")
    target_audience: str | None = Field(default=None, description="Target audience / Ideal Customer Profile")
    contact_emails: list[str] = Field(default_factory=list)
    leadership: list[LeadershipMember] = Field(default_factory=list)
    confidence_score: float = Field(ge=0.0, le=1.0, default=0.0)
    source_urls: list[str] = Field(default_factory=list)
    evidence: list[EvidenceSnippet] = Field(default_factory=list)
    missing_fields: list[str] = Field(default_factory=list)
    extraction_timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    processing_status: ProcessingStatus = ProcessingStatus.FAILED
    error_reason: str | None = None
    external_search_used: bool = False

    @field_validator("contact_emails")
    @classmethod
    def _dedupe_lower_emails(cls, emails: list[str]) -> list[str]:
        seen: list[str] = []
        for e in emails:
            e_norm = e.strip().lower()
            if e_norm and e_norm not in seen:
                seen.append(e_norm)
        return seen


class LLMLeader(BaseModel):
    name: str
    role: str
    linkedin_url: str | None = None
    source_url: str | None = None


class LLMExtractionPayload(BaseModel):
    """What the LLM is allowed to say - deliberately narrower than CompanyProfile.

    Domain, timestamp, status, confidence, first-party/external labels and missing fields
    are all computed by the pipeline, so the model is never in a position to invent them.
    """

    company_name: str | None = None
    overview: str | None = None
    target_audience: str | None = None
    contact_emails: list[str] = Field(default_factory=list)
    leadership: list[LLMLeader] = Field(default_factory=list)
    evidence: list[EvidenceSnippet] = Field(default_factory=list)

    @field_validator("company_name", "overview", "target_audience")
    @classmethod
    def _blank_is_missing(cls, value: str | None) -> str | None:
        value = (value or "").strip()
        return None if value.lower() in ("", "null", "none", "n/a", "unknown") else value
