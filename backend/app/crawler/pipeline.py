"""Per-domain crawl: homepage -> best page of each core type -> follow-ups for what is still missing."""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field

from app.core.config import Settings
from app.core.events import ProgressEmitter
from app.core.logging import get_logger, log_extra
from app.crawler.browser import BrowserSession, PageFetchResult
from app.crawler.content import ExtractedPage, clean_html_to_text, company_emails, passages_about_people
from app.crawler.discovery import (
    DiscoveredLink,
    extract_internal_links,
    normalize_domain_to_url,
    select_follow_up_pages,
    select_pages_to_crawl,
    url_key,
)
from app.schemas.job import PageCrawlRecord

logger = get_logger("crawler.pipeline")

_MIN_USEFUL_CHARS = 80
_FOLLOW_UP_CHARS = 1500


@dataclass
class CrawlOutcome:
    domain: str
    homepage_url: str
    page_records: list[PageCrawlRecord] = field(default_factory=list)
    extracted_pages: list[ExtractedPage] = field(default_factory=list)
    domain_blocked: bool = False
    domain_error: str | None = None


async def crawl_domain(domain: str, settings: Settings, emitter: ProgressEmitter) -> CrawlOutcome:
    homepage_url = normalize_domain_to_url(domain)
    outcome = CrawlOutcome(domain=domain, homepage_url=homepage_url)

    emitter.emit("initialising_browser", "Starting headless browser session", domain=domain)
    async with BrowserSession(settings) as session:
        emitter.emit("visiting_homepage", f"Fetching {homepage_url}", domain=domain, url=homepage_url)
        home = DiscoveredLink(url=homepage_url, page_type="homepage", weight=100)
        result = await session.fetch(homepage_url, base_url=homepage_url)
        _record_page(outcome, home, result, settings, emitter)
        if not result.ok:
            outcome.domain_blocked = _status_for_error(result.error) == "blocked"
            outcome.domain_error = explain_error(result.error)
            return outcome

        links = extract_internal_links(result.html, homepage_url)
        visited = {url_key(homepage_url)}

        async def visit(batch: list[DiscoveredLink]) -> None:
            visited.update(url_key(link.url) for link in batch)
            emitter.emit(
                "crawling_pages", f"Opening {_count(len(batch), 'page')}", domain=domain,
            )
            results = await asyncio.gather(*[session.fetch(link.url, base_url=homepage_url) for link in batch])
            for link, fetched in zip(batch, results):
                _record_page(outcome, link, fetched, settings, emitter)
                if fetched.ok:
                    # About pages often link to a team page the homepage does not mention.
                    known = {url_key(existing.url) for existing in links}
                    links.extend(
                        found for found in extract_internal_links(fetched.html, link.url)
                        if url_key(found.url) not in known
                    )

        first_pass = select_pages_to_crawl(links, settings.max_pages_per_domain)
        emitter.emit(
            "discovering_pages", f"Found {len(links)} internal links, selected {len(first_pass)}",
            domain=domain, urls=[c.url for c in first_pass], page_types=[c.page_type for c in first_pass],
        )
        if first_pass:
            await visit(first_pass)

        need_emails = not company_emails(outcome.extracted_pages, domain)
        need_people = not any(page.page_type == "team" for page in outcome.extracted_pages)
        follow_ups = select_follow_up_pages(
            links, visited, need_people, need_emails, settings.max_pages_per_domain - len(visited),
        )
        if follow_ups:
            gaps = [name for name, missing in (("contact email", need_emails), ("team page", need_people)) if missing]
            emitter.emit(
                "discovering_pages", f"Still missing: {', '.join(gaps)}. Trying {_count(len(follow_ups), 'more page')}",
                domain=domain, urls=[c.url for c in follow_ups],
            )
            await visit(follow_ups)

    log_extra(logger, 20, "crawl complete", domain=domain, pages_fetched=len(outcome.extracted_pages))
    return outcome


async def fetch_named_pages(
    urls: list[str], outcome: CrawlOutcome, settings: Settings, emitter: ProgressEmitter,
) -> list[ExtractedPage]:
    """Open company pages that search pointed to, so claims rest on the page and not on a snippet."""
    found: list[ExtractedPage] = []
    async with BrowserSession(settings) as session:
        results = await asyncio.gather(*[session.fetch(url, base_url=outcome.homepage_url) for url in urls])
    for url, result in zip(urls, results):
        record = PageCrawlRecord(
            url=url, page_type="search_result", status="fetched", http_status_code=result.status_code,
        )
        outcome.page_records.append(record)
        if not result.ok:
            record.status, record.error = _status_for_error(result.error), explain_error(result.error)
            emitter.emit("page_failed", f"{url}: {record.error}", domain=outcome.domain, url=url, status=record.status)
            continue
        page = clean_html_to_text(result.html, url, max_chars=60_000)
        page.text = passages_about_people(page.text, settings.max_content_chars_per_page)
        record.content_chars_extracted = len(page.text)
        emitter.emit(
            "extracting_content", f"{url}: {len(page.text)} characters mentioning leadership", domain=outcome.domain,
            url=url, status=record.status, http_status=result.status_code, chars=len(page.text),
        )
        if page.text:
            found.append(page)
    return found


def _record_page(
    outcome: CrawlOutcome, link: DiscoveredLink, result: PageFetchResult, settings: Settings, emitter: ProgressEmitter,
) -> None:
    """Clean one fetched page, add it to the outcome and report what happened."""
    record = PageCrawlRecord(
        url=link.url, page_type=link.page_type, status="fetched", http_status_code=result.status_code,
    )
    outcome.page_records.append(record)
    if not result.ok:
        record.status, record.error = _status_for_error(result.error), explain_error(result.error)
        emitter.emit(
            "page_failed", f"{link.url}: {record.error}", domain=outcome.domain, url=link.url, status=record.status,
        )
        return

    page = clean_html_to_text(result.html, link.url, max_chars=60_000)
    page.page_type = link.page_type
    remaining = settings.max_total_content_chars - sum(len(p.text) for p in outcome.extracted_pages)
    if len(page.text) < _MIN_USEFUL_CHARS:
        record.status = "no_content"
        page.text = ""
    elif link.page_type == "legal":
        page.text = ""  # legal pages are only visited for contact addresses
    elif remaining < _FOLLOW_UP_CHARS:
        # The budget is spent, so take just the part a follow-up page is visited for.
        page.text = passages_about_people(page.text, _FOLLOW_UP_CHARS)
    else:
        page.text = page.text[: min(remaining, settings.max_content_chars_per_page)]
    record.content_chars_extracted = len(page.text)
    if page.text or page.emails_found:
        outcome.extracted_pages.append(page)
    emitter.emit(
        "extracting_content", f"{link.url}: {_describe(page)}", domain=outcome.domain,
        url=link.url, status=record.status, http_status=result.status_code, chars=len(page.text),
        emails=len(page.emails_found),
    )


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def _describe(page: ExtractedPage) -> str:
    found = [f"{len(page.text)} characters of clean text"] if page.text else []
    if page.emails_found:
        found.append(_count(len(page.emails_found), "email"))
    return ", ".join(found) or "nothing useful"


def explain_error(error: str | None) -> str:
    """Turn the browser layer's error codes into something a reader can act on."""
    error = error or "unknown error"
    if "ERR_NAME_NOT_RESOLVED" in error:
        return "this domain does not exist or has no website"
    if error == "disallowed_by_robots_txt":
        return "robots.txt does not allow this page"
    if error.startswith("http_"):
        return f"the site answered HTTP {error.removeprefix('http_')}"
    kind, _, detail = error.partition(":")
    if kind == "blocked":
        return f"the site blocked access ({detail})" if detail.startswith("HTTP") else "the site showed a bot check"
    if kind == "timeout":
        return f"timed out ({detail})"
    if code := re.search(r"net::(\w+)", error):
        return f"connection failed ({code.group(1)})"
    return detail or error


def _status_for_error(error: str | None) -> str:
    if error and error.startswith(("blocked", "disallowed")):
        return "blocked"
    if error and error.startswith("timeout"):
        return "timeout"
    return "http_error"
