from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.db.database import get_session
from app.services.company_service import get_company, list_companies
from app.services.export_service import companies_to_csv, companies_to_output_json, company_to_dict

router = APIRouter(prefix="/api/export", tags=["export"])


def _download(filename: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{filename}"'}


@router.get("/output.json")
def export_output_json(session: Session = Depends(get_session)) -> PlainTextResponse:
    companies = list_companies(session, sort_by="extraction_timestamp", sort_dir="desc")
    return PlainTextResponse(companies_to_output_json(companies), media_type="application/json", headers=_download("output.json"))


@router.get("/companies.csv")
def export_csv(session: Session = Depends(get_session)) -> PlainTextResponse:
    companies = list_companies(session, sort_by="extraction_timestamp", sort_dir="desc")
    return PlainTextResponse(companies_to_csv(companies), media_type="text/csv; charset=utf-8", headers=_download("companies.csv"))


@router.get("/company/{company_id}.json")
def export_company_json(company_id: str, session: Session = Depends(get_session)) -> PlainTextResponse:
    company = get_company(session, company_id)
    if company is None:
        raise HTTPException(status_code=404, detail="company not found")
    return PlainTextResponse(json.dumps(company_to_dict(company), indent=2, ensure_ascii=False), media_type="application/json",
                             headers=_download(f"{company.domain}.json"))
