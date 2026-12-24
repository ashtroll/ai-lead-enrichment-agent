"""Scores and classifies a finished domain run.

Both are computed from verified data rather than asked of the LLM: models rate their own
answers generously, and a score is only useful if two runs with the same evidence agree.
"""
from __future__ import annotations

from app.crawler.pipeline import CrawlOutcome
from app.schemas.company import CompanyProfile, ProcessingStatus


def confidence_breakdown(profile: CompanyProfile) -> list[dict]:
    """How each part of the profile contributes, weighted by importance and how well it is backed."""
    quoted = {item.field for item in profile.evidence}

    def written(label: str, name: str, weight: float) -> dict:
        if not getattr(profile, name):
            return {"label": label, "points": 0.0, "max": weight, "reason": "Not found"}
        if name in quoted:
            return {"label": label, "points": weight, "max": weight, "reason": "Backed by a quote from the site"}
        return {"label": label, "points": weight / 2, "max": weight, "reason": "No exact quote found to back it"}

    people = profile.leadership
    linked = sum(bool(person.linkedin_url) for person in people)
    if any(person.source == "first_party" for person in people):
        leadership = (0.30, "Named on the company's own site")
    elif people:
        leadership = (0.20, "Named only on other sites, at least two agreeing")
    else:
        leadership = (0.0, "Not found")
    return [
        written("Overview", "overview", 0.25),
        written("Target audience", "target_audience", 0.20),
        {
            "label": "Contact email", "points": 0.15 if profile.contact_emails else 0.0, "max": 0.15,
            "reason": "Published on the site" if profile.contact_emails else "Not found",
        },
        {"label": "Leadership", "points": leadership[0], "max": 0.30, "reason": leadership[1]},
        {
            "label": "LinkedIn profiles", "points": 0.10 * linked / len(people) if people else 0.0, "max": 0.10,
            "reason": f"{linked} of {len(people)} found" if people else "Not found",
        },
    ]


def confidence(profile: CompanyProfile) -> float:
    return round(sum(part["points"] for part in confidence_breakdown(profile)), 2)


def missing_fields(profile: CompanyProfile) -> list[str]:
    fields = ("company_name", "overview", "target_audience", "contact_emails", "leadership")
    missing = [name for name in fields if not getattr(profile, name)]
    if profile.leadership and not all(person.linkedin_url for person in profile.leadership):
        missing.append("leadership.linkedin_url")
    return missing


def classify(
    crawl: CrawlOutcome, profile: CompanyProfile | None, extraction_error: str | None = None,
) -> tuple[ProcessingStatus, str | None]:
    """Success means every assignment field was filled. LinkedIn is "if discoverable", so it does not count."""
    if crawl.domain_blocked:
        return ProcessingStatus.BLOCKED, crawl.domain_error
    if not any(page.text for page in crawl.extracted_pages):
        if crawl.domain_error:
            return ProcessingStatus.FAILED, crawl.domain_error
        return ProcessingStatus.NO_CONTENT, "no page yielded usable text"
    if profile is None:
        return ProcessingStatus.FAILED, extraction_error or "extraction failed"
    if not (profile.overview or profile.target_audience or profile.leadership or profile.contact_emails):
        return ProcessingStatus.NO_CONTENT, extraction_error or "the pages read say nothing about a company"
    missing = [name for name in missing_fields(profile) if name != "leadership.linkedin_url"]
    if not missing:
        return ProcessingStatus.SUCCESS, None
    reason = f"missing: {', '.join(missing)}"
    return ProcessingStatus.PARTIAL, f"{reason} ({extraction_error})" if extraction_error else reason
