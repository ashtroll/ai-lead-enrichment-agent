from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from app.api.schemas_api import CreateJobRequest, CreateJobResponse
from app.core.config import get_settings
from app.core.exceptions import DomainValidationError
from app.core.logging import get_logger
from app.crawler.discovery import validate_domain
from app.db.database import SessionLocal, get_session
from app.db.models import EventORM, JobORM, iso_utc
from app.services.event_bus import event_bus
from app.services.job_service import create_job, fail_job, get_job, list_jobs, run_job

router = APIRouter(prefix="/api/jobs", tags=["jobs"])
logger = get_logger("api.jobs")

# asyncio only keeps weak references to tasks; without this a running job could be collected.
_running: set[asyncio.Task] = set()
# One job at a time: jobs share a browser-sized memory budget and one Groq rate limit.
_job_slot = asyncio.Semaphore(1)


async def _run_job_background(job_id: str, domains: list[str]) -> None:
    async with _job_slot:
        with SessionLocal() as session:
            try:
                await run_job(session, job_id, domains, settings=get_settings())
            except Exception:  # noqa: BLE001 - run_job isolates domains; this is the last resort
                logger.exception("job %s crashed outside domain isolation", job_id)
                fail_job(session, job_id)


@router.post("", response_model=CreateJobResponse, status_code=201)
async def create_job_endpoint(payload: CreateJobRequest, session: Session = Depends(get_session)) -> CreateJobResponse:
    valid: list[str] = []
    errors: dict[str, str] = {}
    for raw in payload.domains:
        try:
            valid.append(validate_domain(raw))
        except DomainValidationError as exc:
            errors[raw] = str(exc)
    if errors:
        raise HTTPException(status_code=422, detail={"message": "Some domains are not valid", "domains": errors})

    domains = list(dict.fromkeys(valid))
    job = create_job(session, domains)
    task = asyncio.create_task(_run_job_background(job.id, domains))
    _running.add(task)
    task.add_done_callback(_running.discard)
    return CreateJobResponse(job_id=job.id, domains=domains, status=job.status)


def _job_dict(job: JobORM) -> dict:
    return {
        "id": job.id, "domains": job.domains, "status": job.status, "created_at": iso_utc(job.created_at),
        "started_at": iso_utc(job.started_at), "completed_at": iso_utc(job.completed_at),
        "companies": [
            {
                "id": c.id, "domain": c.domain, "company_name": c.company_name,
                "processing_status": c.processing_status, "confidence_score": c.confidence_score,
            }
            for c in job.companies
        ],
    }


@router.get("")
def list_jobs_endpoint(session: Session = Depends(get_session)) -> list[dict]:
    return [_job_dict(job) for job in list_jobs(session)]


@router.get("/{job_id}")
def get_job_endpoint(job_id: str, session: Session = Depends(get_session)) -> dict:
    job = get_job(session, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return _job_dict(job)


def _event_dict(event: EventORM) -> dict:
    return {
        "id": event.id, "domain": event.domain, "stage": event.stage, "message": event.message,
        "data": event.data, "timestamp": iso_utc(event.ts),
    }


@router.get("/{job_id}/events")
async def stream_job_events(job_id: str) -> EventSourceResponse:
    with SessionLocal() as session:
        if get_job(session, job_id) is None:
            raise HTTPException(status_code=404, detail="job not found")

    async def stream():
        # Events are read from the database; the bus only signals that there is something new.
        # Subscribing before the first read means nothing can slip between the two.
        queue = event_bus.subscribe(job_id)
        last_id = 0
        try:
            while True:
                with SessionLocal() as session:
                    job = get_job(session, job_id)
                    status = job.status if job else "failed"
                    rows = session.query(EventORM).filter(EventORM.job_id == job_id, EventORM.id > last_id)
                    for row in rows.order_by(EventORM.id):
                        last_id = row.id
                        yield {"event": "progress", "id": str(row.id), "data": json.dumps(_event_dict(row))}
                if status in ("completed", "failed"):
                    yield {"event": "done", "data": json.dumps({"status": status})}
                    return
                try:
                    await asyncio.wait_for(queue.get(), timeout=3)
                except TimeoutError:
                    pass  # also look now and then: a CLI run is another process and cannot signal us
        finally:
            event_bus.unsubscribe(job_id, queue)

    return EventSourceResponse(stream())
