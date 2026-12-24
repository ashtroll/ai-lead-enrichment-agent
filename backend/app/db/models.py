"""SQLAlchemy ORM models. Thin storage layer - business objects are the Pydantic schemas."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(value: datetime | None) -> str | None:
    """SQLite drops the timezone; without it browsers would read these UTC times as local."""
    return value.replace(tzinfo=timezone.utc).isoformat() if value else None


class JobORM(Base):
    __tablename__ = "jobs"

    runner: Mapped[str] = mapped_column(String, default="api")  # "api" or "cli": which process runs it

    id: Mapped[str] = mapped_column(String, primary_key=True)
    domains: Mapped[list] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    companies: Mapped[list["CompanyORM"]] = relationship(back_populates="job", cascade="all, delete-orphan")
    pages: Mapped[list["PageORM"]] = relationship(back_populates="job", cascade="all, delete-orphan")
    usage: Mapped[list["UsageORM"]] = relationship(back_populates="job", cascade="all, delete-orphan")
    events: Mapped[list["EventORM"]] = relationship(back_populates="job", cascade="all, delete-orphan")


class CompanyORM(Base):
    __tablename__ = "companies"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"))
    domain: Mapped[str] = mapped_column(String, index=True)
    company_name: Mapped[str | None] = mapped_column(String, nullable=True)
    overview: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_audience: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_emails: Mapped[list] = mapped_column(JSON, default=list)
    leadership: Mapped[list] = mapped_column(JSON, default=list)
    confidence_score: Mapped[float] = mapped_column(Float, default=0.0)
    source_urls: Mapped[list] = mapped_column(JSON, default=list)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    missing_fields: Mapped[list] = mapped_column(JSON, default=list)
    processing_status: Mapped[str] = mapped_column(String, default="failed")
    error_reason: Mapped[str | None] = mapped_column(String, nullable=True)
    external_search_used: Mapped[bool] = mapped_column(default=False)
    extraction_timestamp: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    job: Mapped["JobORM"] = relationship(back_populates="companies")


class PageORM(Base):
    __tablename__ = "pages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"))
    domain: Mapped[str] = mapped_column(String, index=True)
    url: Mapped[str] = mapped_column(String)
    page_type: Mapped[str] = mapped_column(String, default="unknown")
    status: Mapped[str] = mapped_column(String)
    http_status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    content_chars_extracted: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(String, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    job: Mapped["JobORM"] = relationship(back_populates="pages")


class UsageORM(Base):
    __tablename__ = "usage"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    job_id: Mapped[str | None] = mapped_column(ForeignKey("jobs.id"), nullable=True)
    domain: Mapped[str | None] = mapped_column(String, nullable=True)
    provider: Mapped[str] = mapped_column(String, default="groq")
    model: Mapped[str] = mapped_column(String)
    call_type: Mapped[str] = mapped_column(String)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, default=0)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    success: Mapped[bool] = mapped_column(default=True)
    error: Mapped[str | None] = mapped_column(String, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    job: Mapped["JobORM"] = relationship(back_populates="usage")


class EventORM(Base):
    """Persisted copy of progress events, so job activity survives a backend restart."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id"))
    domain: Mapped[str | None] = mapped_column(String, nullable=True)
    stage: Mapped[str] = mapped_column(String)
    message: Mapped[str] = mapped_column(Text)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    ts: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    job: Mapped["JobORM"] = relationship(back_populates="events")
