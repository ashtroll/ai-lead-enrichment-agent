from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.database import get_session
from app.extraction.pricing import PRICING_SOURCE_NOTE, PRICING_USD_PER_MILLION_TOKENS
from app.services.usage_service import dashboard_summary, usage_summary

router = APIRouter(prefix="/api", tags=["usage"])


@router.get("/usage")
def usage_endpoint(session: Session = Depends(get_session)) -> dict:
    summary = usage_summary(session)
    summary["pricing_source_note"] = PRICING_SOURCE_NOTE
    summary["pricing_table"] = {
        model: {"input_usd_per_million": i, "output_usd_per_million": o}
        for model, (i, o) in PRICING_USD_PER_MILLION_TOKENS.items()
    }
    return summary


@router.get("/dashboard")
def dashboard_endpoint(session: Session = Depends(get_session)) -> dict:
    return dashboard_summary(session)
