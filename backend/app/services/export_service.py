from __future__ import annotations

import csv
import io
import json

from app.db.models import CompanyORM, iso_utc


def company_to_dict(company: CompanyORM) -> dict:
    return {
        "domain": company.domain,
        "company_name": company.company_name,
        "overview": company.overview,
        "target_audience": company.target_audience,
        "contact_emails": company.contact_emails,
        "leadership": company.leadership,
        "confidence_score": company.confidence_score,
        "source_urls": company.source_urls,
        "evidence": company.evidence,
        "missing_fields": company.missing_fields,
        "processing_status": company.processing_status,
        "error_reason": company.error_reason,
        "external_search_used": company.external_search_used,
        "extraction_timestamp": iso_utc(company.extraction_timestamp),
    }


def companies_to_output_json(companies: list[CompanyORM]) -> str:
    return json.dumps([company_to_dict(c) for c in companies], indent=2, ensure_ascii=False)


def companies_to_csv(companies: list[CompanyORM]) -> str:
    buffer = io.StringIO()
    fieldnames = [
        "domain", "company_name", "overview", "target_audience", "contact_emails",
        "leadership", "linkedin_urls", "confidence_score", "processing_status",
        "missing_fields", "source_urls", "extraction_timestamp",
    ]
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for c in companies:
        writer.writerow({
            "domain": c.domain,
            "company_name": c.company_name or "",
            "overview": c.overview or "",
            "target_audience": c.target_audience or "",
            "contact_emails": "; ".join(c.contact_emails or []),
            "leadership": "; ".join(f"{lm['name']} ({lm['role']})" for lm in (c.leadership or [])),
            "linkedin_urls": "; ".join(lm["linkedin_url"] for lm in (c.leadership or []) if lm.get("linkedin_url")),
            "confidence_score": c.confidence_score,
            "processing_status": c.processing_status,
            "missing_fields": "; ".join(c.missing_fields or []),
            "source_urls": "; ".join(c.source_urls or []),
            "extraction_timestamp": iso_utc(c.extraction_timestamp),
        })
    return buffer.getvalue()
