from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import CompanyORM, EventORM, JobORM, PageORM, UsageORM, iso_utc

_SUMS = (
    func.count(UsageORM.id),
    func.coalesce(func.sum(UsageORM.input_tokens), 0),
    func.coalesce(func.sum(UsageORM.output_tokens), 0),
    func.coalesce(func.sum(UsageORM.estimated_cost_usd), 0.0),
)


def _totals(row) -> dict:
    calls, tokens_in, tokens_out, cost = row
    return {
        "calls": calls, "input_tokens": int(tokens_in), "output_tokens": int(tokens_out),
        "total_tokens": int(tokens_in + tokens_out), "estimated_cost_usd": round(float(cost), 6),
    }


def usage_summary(session: Session) -> dict:
    def grouped(column, key: str) -> list[dict]:
        rows = session.execute(select(column, *_SUMS).where(column.is_not(None)).group_by(column)).all()
        return sorted(({key: row[0]} | _totals(row[1:]) for row in rows), key=lambda r: -r["total_tokens"])

    calls = session.execute(select(UsageORM).order_by(UsageORM.timestamp.desc()).limit(100)).scalars()
    page_failures = session.execute(
        select(PageORM).where(PageORM.status != "fetched").order_by(PageORM.fetched_at.desc()).limit(100)
    ).scalars()
    log = session.execute(select(EventORM).order_by(EventORM.id.desc()).limit(300)).scalars()
    return _totals(session.execute(select(*_SUMS)).one()) | {
        "failed_calls": session.execute(select(func.count(UsageORM.id)).where(UsageORM.success.is_(False))).scalar_one(),
        "by_domain": grouped(UsageORM.domain, "domain"),
        "by_model": grouped(UsageORM.model, "model"),
        "calls_log": [
            {
                "id": c.id, "job_id": c.job_id, "domain": c.domain, "model": c.model, "call_type": c.call_type,
                "input_tokens": c.input_tokens, "output_tokens": c.output_tokens,
                "estimated_cost_usd": c.estimated_cost_usd, "success": c.success, "error": c.error,
                "latency_ms": c.latency_ms, "timestamp": iso_utc(c.timestamp),
            }
            for c in calls
        ],
        "page_failures": [
            {
                "url": p.url, "domain": p.domain, "status": p.status, "http_status_code": p.http_status_code,
                "error": p.error, "timestamp": iso_utc(p.fetched_at),
            }
            for p in page_failures
        ],
        "events": [
            {"id": e.id, "job_id": e.job_id, "domain": e.domain, "stage": e.stage, "message": e.message, "timestamp": iso_utc(e.ts)}
            for e in log
        ],
    }


def dashboard_summary(session: Session) -> dict:
    """Totals across every run, including repeat runs of the same domain."""
    status_rows = session.execute(
        select(CompanyORM.processing_status, func.count(CompanyORM.id)).group_by(CompanyORM.processing_status)
    ).all()
    average = session.execute(
        select(func.avg(CompanyORM.confidence_score)).where(CompanyORM.processing_status.in_(["success", "partial"]))
    ).scalar_one()
    page_rows = session.execute(select(PageORM.status, func.count(PageORM.id)).group_by(PageORM.status)).all()
    return {
        "total_jobs": session.execute(select(func.count(JobORM.id))).scalar_one(),
        "total_runs": sum(count for _, count in status_rows),
        "unique_companies": session.execute(select(func.count(func.distinct(CompanyORM.domain)))).scalar_one(),
        "status_counts": {status: count for status, count in status_rows},
        "page_counts": {status: count for status, count in page_rows},
        "average_confidence_score": round(float(average), 3) if average is not None else None,
        "usage": _totals(session.execute(select(*_SUMS)).one()),
    }
