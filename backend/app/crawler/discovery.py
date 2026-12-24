"""Link discovery and relevance prioritisation.

We do not crawl blindly - we extract every internal link from a page, score
it against a small keyword taxonomy, and only keep the top N most relevant
for the agent to decide whether to visit.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup

from app.core.exceptions import DomainValidationError

_DOMAIN_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")


def validate_domain(raw: str) -> str:
    """Normalises user input down to a bare domain, rejecting obvious garbage."""
    candidate = raw.strip().lower()
    for prefix in ("https://", "http://"):
        if candidate.startswith(prefix):
            candidate = candidate[len(prefix):]
    candidate = candidate.split("/")[0].split("?")[0].split("#")[0]
    candidate = candidate.removeprefix("www.")
    if not candidate or not _DOMAIN_RE.match(candidate):
        raise DomainValidationError(f"'{raw}' is not a valid domain")
    return candidate


# Matched against whole path segments, never substrings: "/solutions/api-lifecycle-management"
# must not count as a management/team page. Higher weight = visited earlier.
_RELEVANCE_RULES: list[tuple[re.Pattern[str], str, int]] = [
    (re.compile(r"(our-|the-|meet-the-)?(team|leadership|people|founders|management|executives)(-team)?"), "team", 10),
    (re.compile(r"about(-.+)?|company|who-we-are|our-story"), "about", 9),
    (re.compile(r"contact(-.+)?|get-in-touch|support"), "contact", 8),
    (re.compile(r"pricing|plans"), "pricing", 5),
    (re.compile(r"products?|platform|solutions|features"), "product", 4),
    (re.compile(r"privacy(-policy|-notice)?"), "legal", 3),
    (re.compile(r"careers|jobs"), "careers", 2),
    (re.compile(r"press(-.+)?|newsroom|news"), "press", 2),
]

# Sections whose people are customers or authors, not company staff.
_IGNORED_SECTIONS = {"customers", "customer-stories", "case-studies", "blog", "docs", "community", "events"}

# Translations of pages we already read in English.
_LOCALE_PREFIXES = {"jp", "ja", "de", "fr", "es", "it", "pt", "pt-br", "ko", "zh", "zh-cn", "zh-tw", "nl", "ru", "tr"}

_SKIP_EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg", ".svg", ".gif", ".zip", ".css", ".js", ".ico", ".webp", ".mp4")

# Reused when the extraction layer has to shrink an oversized prompt: company-owned
# About/Team/Contact pages are evidence-rich (leadership, emails) and must survive longer
# than testimonial-heavy Product/Pricing/solutions pages or low-signal Careers/Press pages.
_PAGE_TYPE_PRIORITY: dict[str, int] = {"homepage": 100, **{pt: w for _, pt, w in _RELEVANCE_RULES}}


def page_type_priority(page_type: str) -> int:
    return _PAGE_TYPE_PRIORITY.get(page_type, 0)


@dataclass
class DiscoveredLink:
    url: str
    page_type: str
    weight: int


def classify_link(url: str) -> tuple[str, int]:
    segments = [seg for seg in urlparse(url).path.lower().split("/") if seg]
    if not segments or segments[0] in _IGNORED_SECTIONS or segments[0] in _LOCALE_PREFIXES:
        return "other", 0
    # The last segment is the most specific: /company/contact-us is a contact page.
    for segment in reversed(segments):
        for pattern, page_type, weight in _RELEVANCE_RULES:
            if pattern.fullmatch(segment):
                return page_type, weight
    return "other", 0


def normalize_domain_to_url(domain: str) -> str:
    domain = domain.strip().lower()
    for prefix in ("https://", "http://"):
        if domain.startswith(prefix):
            domain = domain[len(prefix):]
    domain = domain.split("/")[0]
    domain = domain.removeprefix("www.")
    return f"https://{domain}"


def is_about_other_companies(url: str) -> bool:
    segments = [seg for seg in urlparse(url).path.lower().split("/") if seg]
    return bool(segments) and segments[0] in _IGNORED_SECTIONS - {"blog"}


def is_file(url: str) -> bool:
    return urlparse(url).path.lower().endswith(_SKIP_EXTENSIONS)


def extract_internal_links(html: str, base_url: str) -> list[DiscoveredLink]:
    soup = BeautifulSoup(html, "html.parser")
    base_host = urlparse(base_url).netloc.removeprefix("www.")

    seen: set[str] = set()
    results: list[DiscoveredLink] = []

    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        absolute = urljoin(base_url, href)
        parsed = urlparse(absolute)
        if parsed.netloc.removeprefix("www.") != base_host:
            continue  # external link - not our job to crawl the whole web
        if any(parsed.path.lower().endswith(ext) for ext in _SKIP_EXTENSIONS):
            continue
        clean_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        key = url_key(clean_url)
        if key in seen:
            continue
        seen.add(key)
        page_type, weight = classify_link(clean_url)
        results.append(DiscoveredLink(url=clean_url, page_type=page_type, weight=weight))

    # Within a page type prefer the shallower path (/pricing over /pricing/compare/x).
    results.sort(key=lambda link: (-link.weight, urlparse(link.url).path.rstrip("/").count("/")))
    return results


def url_key(url: str) -> str:
    """Identity of a page for deduplication: ignores scheme, www and trailing slash."""
    parsed = urlparse(url)
    return parsed.netloc.lower().removeprefix("www.") + parsed.path.rstrip("/")


_FIRST_PASS_TYPES = ("team", "about", "contact", "pricing", "product")


def select_pages_to_crawl(links: list[DiscoveredLink], max_pages: int) -> list[DiscoveredLink]:
    """First pass: the best page of each core type. Remaining budget is kept for follow-ups."""
    chosen: dict[str, DiscoveredLink] = {}
    for link in links:
        if link.page_type in _FIRST_PASS_TYPES:
            chosen.setdefault(link.page_type, link)
    return sorted(chosen.values(), key=lambda link: -link.weight)[: max(max_pages - 1, 0)]


def select_follow_up_pages(
    links: list[DiscoveredLink], visited: set[str], need_people: bool, need_emails: bool, budget: int,
) -> list[DiscoveredLink]:
    """Second pass: only pages likely to fill a gap the first pass left open."""
    wanted: list[str] = []
    if need_emails:
        wanted += ["contact", "legal"]
    if need_people:
        wanted += ["team", "about", "press"]
    chosen: list[DiscoveredLink] = []
    for page_type in wanted:
        for link in links:
            if link.page_type == page_type and url_key(link.url) not in visited and link not in chosen:
                chosen.append(link)
                break  # one per type keeps the crawl polite
    return chosen[: max(budget, 0)]
