"""Job orchestration: runs the research loop for every domain in a job.

The one hard rule here: an exception raised while researching domain N must
never prevent domains N+1..end from running. Every domain gets its own
try/except around the entire research loop, and failures are recorded as
data (a FAILED CompanyProfile + logged error), never raised past this layer.
"""
from __future__ import annotations

import traceback
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.agents.research_loop import DomainRunResult, run_domain_research
from app.agents.search import TavilySearchClient
from app.core.config import Settings, get_settings
from app.core.events import ProgressEmitter, ProgressEvent
from app.core.exceptions import DomainValidationError
from app.core.logging import get_logger, log_extra
from app.crawler.discovery import validate_domain
from app.db.models import CompanyORM, EventORM, JobORM, PageORM, UsageORM
from app.extraction.groq_client import GroqExtractor
from app.schemas.company import CompanyProfile, ProcessingStatus
from app.services.event_bus import event_bus

logger = get_logger("services.job")


def create_job(session: Session, domains: list[str], runner: str = "api") -> JobORM:
    job = JobORM(id=str(uuid.uuid4()), domains=domains, status="pending", runner=runner)
    session.add(job)
    session.commit()
    session.refresh(job)
    return job


def list_jobs(session: Session, limit: int = 50) -> list[JobORM]:
    stmt = select(JobORM).order_by(JobORM.created_at.desc()).limit(limit)
    return list(session.execute(stmt).scalars().all())


def fail_job(session: Session, job_id: str) -> None:
    """Close a job that died outside per-domain isolation, so clients stop waiting for it."""
    session.rollback()
    session.execute(update(JobORM).where(JobORM.id == job_id).values(status="failed", completed_at=datetime.now(timezone.utc)))
    session.commit()
    event_bus.publish(job_id)


def fail_interrupted_jobs(session: Session) -> None:
    """API jobs run inside the server, so any still open at startup were cut off by a restart.

    A CLI job is a separate process that may well still be running, so it is left alone.
    """
    unfinished = JobORM.status.in_(["pending", "running"]) & (JobORM.runner == "api")
    session.execute(update(JobORM).where(unfinished).values(status="failed"))
    session.commit()


def get_job(session: Session, job_id: str) -> JobORM | None:
    return session.get(JobORM, job_id)


async def run_job(
    session: Session,
    job_id: str,
    domains: list[str],
    settings: Settings | None = None,
    cli_sink=None,
) -> list[CompanyProfile]:
    settings = settings or get_settings()
    job = session.get(JobORM, job_id)
    if job is None:
        raise ValueError(f"job {job_id} not found")

    job.status = "running"
    job.started_at = datetime.now(timezone.utc)
    session.commit()

    extractor = GroqExtractor(settings)
    search_client = TavilySearchClient(settings)
    profiles: list[CompanyProfile] = []

    def sink(event: ProgressEvent) -> None:
        session.add(EventORM(job_id=job_id, domain=event.domain, stage=event.stage, message=event.message, data=event.data))
        session.commit()
        event_bus.publish(job_id)
        if cli_sink:
            cli_sink(event)

    for raw_domain in dict.fromkeys(domains):
        emitter = ProgressEmitter(job_id, sink=sink)
        try:
            domain = validate_domain(raw_domain)
        except DomainValidationError as exc:
            emitter.emit("domain_rejected", str(exc), domain=raw_domain)
            profile = CompanyProfile(domain=raw_domain, processing_status=ProcessingStatus.FAILED, error_reason=str(exc))
            _persist_company(session, job_id, profile)
            profiles.append(profile)
            continue

        emitter.emit("job_domain_start", f"Starting research for {domain}", domain=domain)
        try:
            result: DomainRunResult = await run_domain_research(
                domain, settings, emitter, job_id, extractor=extractor, search_client=search_client,
            )
        except Exception as exc:  # noqa: BLE001 - this is the isolation boundary; nothing escapes it
            tb = traceback.format_exc()
            log_extra(logger, 40, "unhandled error researching domain", domain=domain, error=str(exc), traceback=tb)
            session.rollback()
            emitter.emit("domain_crashed", f"Unexpected error: {type(exc).__name__}", domain=domain)
            profile = CompanyProfile(
                domain=domain, processing_status=ProcessingStatus.FAILED,
                error_reason=f"unexpected {type(exc).__name__}: {str(exc)[:200]}",
            )
            _persist_company(session, job_id, profile)
            profiles.append(profile)
            continue

        _persist_company(session, job_id, result.profile)
        _persist_pages(session, job_id, domain, result.page_records)
        _persist_usage(session, job_id, result.usage_records)
        profiles.append(result.profile)

    job.status = "completed"
    job.completed_at = datetime.now(timezone.utc)
    session.commit()
    event_bus.publish(job_id)
    return profiles


def _persist_company(session: Session, job_id: str, profile: CompanyProfile) -> None:
    row = CompanyORM(
        id=str(uuid.uuid4()), job_id=job_id, domain=profile.domain, company_name=profile.company_name,
        overview=profile.overview, target_audience=profile.target_audience,
        contact_emails=profile.contact_emails, leadership=[lm.model_dump() for lm in profile.leadership],
        confidence_score=profile.confidence_score, source_urls=profile.source_urls,
        evidence=[e.model_dump() for e in profile.evidence], missing_fields=profile.missing_fields,
        processing_status=profile.processing_status,
        error_reason=profile.error_reason, external_search_used=profile.external_search_used,
        extraction_timestamp=profile.extraction_timestamp,
    )
    session.add(row)
    session.commit()


def _persist_pages(session: Session, job_id: str, domain: str, pages) -> None:
    for p in pages:
        session.add(PageORM(
            job_id=job_id, domain=domain, url=p.url, page_type=p.page_type,
            status=p.status,
            http_status_code=p.http_status_code, content_chars_extracted=p.content_chars_extracted,
            error=p.error, fetched_at=p.fetched_at,
        ))
    session.commit()


def _persist_usage(session: Session, job_id: str, usage_records) -> None:
    for u in usage_records:
        session.add(UsageORM(
            id=u.id, job_id=job_id, domain=u.domain, provider=u.provider, model=u.model,
            call_type=u.call_type, input_tokens=u.input_tokens, output_tokens=u.output_tokens,
            total_tokens=u.total_tokens, estimated_cost_usd=u.estimated_cost_usd,
            success=u.success, error=u.error, latency_ms=u.latency_ms, timestamp=u.timestamp,
        ))
    session.commit()
