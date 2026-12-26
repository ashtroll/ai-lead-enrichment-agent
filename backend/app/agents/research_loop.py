"""The autonomous research loop for one company.

Crawl -> extract -> verify -> look at what is missing -> decide whether a search is worth it.
Each decision is bounded (page budget, query budget) and stops as soon as the gap is closed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

from app.agents.search import TavilySearchClient, fit_snippets
from app.core.config import Settings
from app.core.events import ProgressEmitter
from app.core.status import classify, confidence, missing_fields
from app.crawler.content import company_emails
from app.crawler.discovery import is_about_other_companies, is_file, url_key
from app.crawler.pipeline import CrawlOutcome, crawl_domain, fetch_named_pages
from app.extraction.grounding import GroundedLeadership, find_linkedin, ground_evidence, ground_leadership, normalise
from app.extraction.groq_client import GroqExtractor
from app.extraction.pricing import format_usage
from app.schemas.company import CompanyProfile, EvidenceSnippet
from app.schemas.job import PageCrawlRecord
from app.schemas.usage import UsageRecord

_LEADERSHIP_QUERIES = 3
_MAX_SEARCHED_PAGES = 3


@dataclass
class DomainRunResult:
    profile: CompanyProfile
    page_records: list[PageCrawlRecord] = field(default_factory=list)
    usage_records: list[UsageRecord] = field(default_factory=list)


async def run_domain_research(
    domain: str,
    settings: Settings,
    emitter: ProgressEmitter,
    job_id: str,
    extractor: GroqExtractor,
    search_client: TavilySearchClient,
) -> DomainRunResult:
    crawl = await crawl_domain(domain, settings, emitter)
    pages = crawl.extracted_pages
    result = DomainRunResult(
        profile=CompanyProfile(domain=domain),
        page_records=crawl.page_records,
    )
    profile = result.profile

    emails = company_emails(pages, domain)
    profile.contact_emails = list(emails)

    error = None
    payload = None
    if any(page.text for page in pages):
        extraction = await extractor.extract(domain, pages, emitter, job_id)
        result.usage_records += extraction.usage_records
        payload, error = extraction.payload, extraction.error

    if payload is not None:
        profile.company_name = payload.company_name
        profile.overview = first_two_sentences(payload.overview)
        profile.target_audience = payload.target_audience
        profile.evidence = ground_evidence(payload.evidence, pages)
        leaders = ground_leadership(payload.leadership, domain, payload.company_name, pages, [])
        _report_rejections(leaders, emitter, domain)
        profile.leadership = leaders.accepted
        profile.evidence += leaders.evidence

        error = await _fill_gaps_with_search(
            profile, crawl, settings, emitter, job_id, extractor, search_client, result.usage_records,
        )
        profile.evidence += [
            EvidenceSnippet(field="contact_emails", snippet=email, source_url=url) for email, url in emails.items()
        ]

    profile.source_urls = [record.url for record in crawl.page_records if record.status == "fetched"]
    profile.missing_fields = missing_fields(profile)
    profile.confidence_score = confidence(profile) if payload is not None else 0.0
    status, reason = classify(crawl, profile if payload is not None else None, error)
    profile.processing_status, profile.error_reason = status.value, reason
    _report_usage(result.usage_records, emitter, domain)
    emitter.emit(
        "saving_results", f"Saving {domain}: {status.value}, confidence {profile.confidence_score:.2f}", domain=domain,
        status=status.value,
    )
    return result


async def _fill_gaps_with_search(
    profile: CompanyProfile, crawl: CrawlOutcome, settings: Settings, emitter: ProgressEmitter, job_id: str,
    extractor: GroqExtractor, search_client: TavilySearchClient, usage: list[UsageRecord],
) -> str | None:
    """Search only for what the company site did not provide. Returns an error if the lookup broke."""
    domain, pages = profile.domain, crawl.extracted_pages
    if profile.leadership and all(person.linkedin_url for person in profile.leadership):
        return None
    if not settings.enable_agentic_search or not search_client.available:
        reason = "TAVILY_API_KEY is not set" if settings.enable_agentic_search else "disabled in configuration"
        emitter.emit("performing_external_search", f"External search skipped: {reason}", domain=domain)
        return None

    profile.external_search_used = True
    queries_left = settings.max_search_queries_per_domain
    error = None
    if not profile.leadership and queries_left >= _LEADERSHIP_QUERIES:
        queries_left -= _LEADERSHIP_QUERIES
        emitter.emit("performing_external_search", "No leadership found on the site yet, searching the web", domain=domain)
        results = await search_client.search_leadership(domain, profile.company_name)
        emitter.emit(
            "performing_external_search", f"Search returned {len(results)} results", domain=domain,
            urls=[item["url"] for item in results],
        )
        own, external = _split_by_owner(results, domain, crawl)
        new_pages = await fetch_named_pages(own, crawl, settings, emitter) if own else []
        snippets = fit_snippets(external, settings.max_search_content_chars)
        if new_pages or snippets:
            # Only leadership is still open, so the pages already read are not sent again.
            second = await extractor.extract(domain, new_pages, emitter, job_id, search_snippets=snippets)
            usage += second.usage_records
            if second.payload is None:
                error = f"leadership lookup failed: {second.error}"
            else:
                leaders = ground_leadership(
                    second.payload.leadership, domain, profile.company_name, pages + new_pages, snippets,
                )
                _report_rejections(leaders, emitter, domain)
                profile.leadership = leaders.accepted
                profile.evidence += leaders.evidence

    without_profile = [person for person in profile.leadership if not person.linkedin_url][:queries_left]
    if without_profile:
        emitter.emit(
            "performing_external_search", f"Looking up LinkedIn profiles: {', '.join(p.name for p in without_profile)}", domain=domain,
        )
        found = await search_client.search_linkedin([p.name for p in without_profile], profile.company_name)
        company = normalise(profile.company_name or domain.split(".")[0])
        for person in without_profile:
            person.linkedin_url = find_linkedin(person.name, company, pages, found)
    return error


def _split_by_owner(results: list[dict], domain: str, crawl: CrawlOutcome) -> tuple[list[str], list[dict]]:
    """Company pages worth opening ourselves, and third-party results usable only as corroboration."""
    visited = {url_key(record.url) for record in crawl.page_records}
    own: list[str] = []
    external: list[dict] = []
    for item in results:
        host = urlparse(item["url"]).netloc.lower().removeprefix("www.")
        if host != domain and not host.endswith("." + domain):
            external.append(item)
            continue
        url = item["url"].split("?")[0].split("#")[0]
        if url_key(url) not in visited and url not in own and not is_about_other_companies(url) and not is_file(url):
            own.append(url)
    return own[:_MAX_SEARCHED_PAGES], external


def _report_rejections(leaders: GroundedLeadership, emitter: ProgressEmitter, domain: str) -> None:
    for item in leaders.rejected:
        emitter.emit("validating_output", f"Rejected leadership entry {item.name}: {item.reason}", domain=domain)


def _report_usage(records: list[UsageRecord], emitter: ProgressEmitter, domain: str) -> None:
    tokens_in = sum(record.input_tokens for record in records)
    tokens_out = sum(record.output_tokens for record in records)
    costs = [record.estimated_cost_usd for record in records]
    cost = None if None in costs else round(sum(costs), 6)
    emitter.emit(
        "tracking_cost", f"Groq usage: {format_usage(tokens_in, tokens_out, cost)}", domain=domain,
        input_tokens=tokens_in, output_tokens=tokens_out, estimated_cost_usd=cost,
    )


def first_two_sentences(text: str | None) -> str | None:
    if not text:
        return None
    return " ".join(re.split(r"(?<=[.!?])\s+(?=[A-Z])", text.strip())[:2])
