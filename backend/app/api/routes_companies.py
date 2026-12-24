from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.status import confidence_breakdown
from app.db.database import get_session
from app.db.models import iso_utc
from app.schemas.company import CompanyProfile
from app.services.company_service import get_company, get_pages_for_company, list_companies
from app.services.export_service import company_to_dict

router = APIRouter(prefix="/api/companies", tags=["companies"])


@router.get("")
def list_companies_endpoint(
    search: str | None = None,
    status: str | None = None,
    sort_by: str = Query("extraction_timestamp"),
    sort_dir: str = Query("desc"),
    session: Session = Depends(get_session),
) -> list[dict]:
    companies = list_companies(session, search=search, status=status, sort_by=sort_by, sort_dir=sort_dir)
    return [company_to_dict(c) | {"id": c.id, "job_id": c.job_id} for c in companies]


@router.get("/{company_id}")
def get_company_endpoint(company_id: str, session: Session = Depends(get_session)) -> dict:
    company = get_company(session, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="company not found")
    pages = get_pages_for_company(session, company.job_id, company.domain)
    profile = CompanyProfile.model_validate(company_to_dict(company))
    extracted = company.confidence_score > 0  # the score stays 0 when extraction itself failed
    return company_to_dict(company) | {
        "confidence_breakdown": confidence_breakdown(profile) if extracted else [],
        "id": company.id,
        "job_id": company.job_id,
        "pages": [
            {
                "url": p.url, "page_type": p.page_type, "status": p.status,
                "http_status_code": p.http_status_code, "content_chars_extracted": p.content_chars_extracted,
                "error": p.error, "fetched_at": iso_utc(p.fetched_at),
            }
            for p in pages
        ],
    }
