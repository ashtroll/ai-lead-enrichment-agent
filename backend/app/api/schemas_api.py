"""Request/response models for the FastAPI layer (kept separate from domain schemas)."""
from __future__ import annotations

from pydantic import BaseModel, Field


class CreateJobRequest(BaseModel):
    domains: list[str] = Field(min_length=1, max_length=25)


class CreateJobResponse(BaseModel):
    job_id: str
    domains: list[str]
    status: str
