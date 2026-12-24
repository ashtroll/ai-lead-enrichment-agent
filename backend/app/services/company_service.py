from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import CompanyORM, PageORM

SORTABLE = {
    "extraction_timestamp": CompanyORM.extraction_timestamp,
    "domain": CompanyORM.domain,
    "company_name": CompanyORM.company_name,
    "confidence_score": CompanyORM.confidence_score,
    "processing_status": CompanyORM.processing_status,
}


def list_companies(
    session: Session,
    search: str | None = None,
    status: str | None = None,
    sort_by: str = "extraction_timestamp",
    sort_dir: str = "desc",
) -> list[CompanyORM]:
    """One row per domain: its most recent research run."""
    newest = (
        select(CompanyORM.domain, func.max(CompanyORM.extraction_timestamp).label("ts"))
        .group_by(CompanyORM.domain).subquery()
    )
    stmt = select(CompanyORM).join(
        newest, (CompanyORM.domain == newest.c.domain) & (CompanyORM.extraction_timestamp == newest.c.ts)
    )
    if search:
        stmt = stmt.where(
            CompanyORM.domain.icontains(search, autoescape=True)
            | CompanyORM.company_name.icontains(search, autoescape=True)
        )
    if status:
        stmt = stmt.where(CompanyORM.processing_status == status)
    column = SORTABLE.get(sort_by, CompanyORM.extraction_timestamp)
    stmt = stmt.order_by(column.desc() if sort_dir == "desc" else column.asc())
    return list(session.execute(stmt).scalars().all())


def get_company(session: Session, company_id: str) -> CompanyORM | None:
    return session.get(CompanyORM, company_id)


def get_pages_for_company(session: Session, job_id: str, domain: str) -> list[PageORM]:
    stmt = select(PageORM).where(PageORM.job_id == job_id, PageORM.domain == domain)
    return list(session.execute(stmt).scalars().all())
