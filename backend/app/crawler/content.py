"""Clean-text extraction from raw HTML.

We never send raw HTML to the LLM. This module strips scripts, styles, SVGs,
nav/footer boilerplate and repeated chrome, keeping headings (marked so the
LLM can still see document structure) and visible body text, plus any emails
found in mailto: links or plain text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import unquote

from bs4 import BeautifulSoup, NavigableString

_REMOVE_TAGS = ("script", "style", "svg", "noscript", "iframe", "canvas", "form", "button")
_BOILERPLATE_SELECTORS = ("nav", "footer", "[role=navigation]", "[aria-hidden=true]")
_EMAIL_RE = re.compile(r"[a-zA-Z0-9._%+\-]+@(?:[a-zA-Z0-9\-]+\.)+[a-zA-Z]{2,}")
_LINKEDIN_PROFILE_RE = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/in/[^/?#\s]+", re.IGNORECASE)
_GENERIC_LOCAL_PARTS = {
    "info", "contact", "hello", "hi", "support", "sales", "press", "media",
    "careers", "jobs", "partnerships", "privacy", "security", "legal",
    "team", "help", "general", "admin",
}


@dataclass
class ExtractedPage:
    url: str
    title: str
    text: str
    emails_found: list[str] = field(default_factory=list)
    headings: list[str] = field(default_factory=list)
    linkedin_profiles: list[tuple[str, str]] = field(default_factory=list)  # (link text, url)
    page_type: str = "other"


def clean_html_to_text(html: str, url: str, max_chars: int) -> ExtractedPage:
    soup = BeautifulSoup(html, "html.parser")

    title_tag = soup.find("title")
    title = title_tag.get_text(strip=True) if title_tag else ""

    for tag in soup.find_all(_REMOVE_TAGS):
        tag.decompose()

    # Harvest contact data before dropping the footer - that is where most sites keep it -
    # and before truncation, so an address at the end of a long page still counts.
    emails = {match.lower() for match in _EMAIL_RE.findall(soup.get_text(" "))}
    linkedin_profiles: list[tuple[str, str]] = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.lower().startswith("mailto:"):
            emails.update(m.lower() for m in _EMAIL_RE.findall(unquote(href[len("mailto:"):].split("?")[0])))
        elif profile := _LINKEDIN_PROFILE_RE.match(href):
            linkedin_profiles.append((a.get_text(" ", strip=True) or a.get("aria-label", ""), profile.group(0)))

    for selector in _BOILERPLATE_SELECTORS:
        for tag in soup.select(selector):
            tag.decompose()

    headings: list[str] = []
    for h in soup.find_all(("h1", "h2", "h3")):
        text = h.get_text(" ", strip=True)
        if text:
            headings.append(text)
            h.replace_with(NavigableString(f"\n## {text}\n"))
    for quote in soup.find_all("blockquote"):
        quote.insert_before("\n[QUOTE] ")
        quote.insert_after("\n")

    body = soup.body or soup
    return ExtractedPage(
        url=url,
        title=title,
        text=_collapse_whitespace(body.get_text(" "))[:max_chars],
        emails_found=sorted(emails),
        headings=headings[:15],
        linkedin_profiles=linkedin_profiles,
    )


def _collapse_whitespace(text: str) -> str:
    text = re.sub(r"[^\S\n]+", " ", text)
    lines = [line.strip() for line in text.split("\n")]
    out: list[str] = []
    for line in lines:
        if line.startswith("## ") or line.startswith("[QUOTE]") or not out:
            out.append(line)
        elif line:
            # Only headings and quotes start new lines; everything else flows together.
            out[-1] = out[-1] + ("\n" if out[-1].startswith("## ") and "\n" not in out[-1] else " ") + line
    return "\n".join(line for line in out if line).strip()


_PEOPLE_RE = re.compile(r"\b(?:co-?founders?|founders?|CEO|CTO|COO|CFO|CPO|chief \w+ officer)\b", re.IGNORECASE)


def passages_about_people(text: str, max_chars: int, margin: int = 200) -> str:
    """The parts of a long page around leadership titles, merged where they overlap."""
    spans: list[list[int]] = []
    for match in _PEOPLE_RE.finditer(text):
        start, end = max(0, match.start() - margin), min(len(text), match.end() + margin)
        if spans and start <= spans[-1][1]:
            spans[-1][1] = end
        else:
            spans.append([start, end])
    return "\n".join(text[start:end] for start, end in spans)[:max_chars]


def company_emails(pages: list[ExtractedPage], domain: str) -> dict[str, str]:
    """Emails on the company's own domain -> page they were found on, generic inboxes first."""
    found: dict[str, str] = {}
    for page in pages:
        for email in page.emails_found:
            host = email.split("@")[1]
            if host == domain or host.endswith("." + domain):
                found.setdefault(email, page.url)
    return dict(sorted(found.items(), key=lambda item: not is_generic_email(item[0])))


def is_generic_email(email: str) -> bool:
    local_part = email.split("@")[0].lower()
    return local_part in _GENERIC_LOCAL_PARTS


def looks_like_bot_block(html: str, status_code: int | None) -> bool:
    if status_code in (403, 429, 503):
        return True
    lowered = html.lower()
    markers = (
        "captcha", "cloudflare", "access denied", "are you a robot",
        "attention required", "checking your browser", "just a moment",
        "bot detection", "unusual traffic",
    )
    return any(marker in lowered for marker in markers) and len(html) < 6000
