"""Checks what the LLM said against the text it was given.

The prompt asks the model not to invent anything; this module does not take its word for it.
Every person, link and quote must be found in a source, and people must be tied to the target
company. Rejections are returned with a reason so they can be shown rather than hidden.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from urllib.parse import urlparse

from app.crawler.content import ExtractedPage
from app.schemas.company import EvidenceSnippet, LeadershipMember, LLMLeader

# Pages about the company itself. Anywhere else, a name with a title is usually a customer.
_STAFF_PAGE_TYPES = {"about", "team"}
_ROLE_WINDOW = 160
_ROLE_ALIASES = {
    "chief executive officer": "ceo", "chief technology officer": "cto", "chief technical officer": "cto",
    "chief financial officer": "cfo", "chief operating officer": "coo", "chief product officer": "cpo",
    "chief marketing officer": "cmo", "chief revenue officer": "cro", "vice president": "vp",
    "chief information security officer": "ciso", "chief information officer": "cio",
    "chief security officer": "cso", "chief human resources officer": "chro",
    "chief executive": "ceo", "co founder": "founder", "cofounder": "founder",
}
_C_LEVEL = r"c(?:[efotpmrisdc]|is|hr)o"  # ceo, cfo, cto, ... plus ciso and chro
# Checked against normalised roles, where "Chief Executive Officer" is already "ceo".
_SENIOR_ROLE_RE = re.compile(
    rf"\b(founder|chief|{_C_LEVEL}|cpto|president|vp|head|director|general manager|general counsel|managing partner|chair(man|woman|person)?)\b"
)
_STAFF_SECTION_RE = re.compile(r"\b(our team|leadership|executive team|founders|management team)\b")
_INVESTOR_SECTION_RE = re.compile(r"\b(investors|backed by|advisors)\b")


@dataclass
class Rejection:
    name: str
    reason: str


@dataclass
class GroundedLeadership:
    accepted: list[LeadershipMember] = field(default_factory=list)
    rejected: list[Rejection] = field(default_factory=list)
    evidence: list[EvidenceSnippet] = field(default_factory=list)


def normalise(text: str) -> str:
    """Lower-case, accent-free, punctuation-free text so quotes compare on their words alone."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch)).lower()
    text = re.sub(r"[’']s\b", "", text)
    text = re.sub(r"[^a-z0-9]+", " ", text.replace("@", " at ")).strip()
    for long_form, short in _ROLE_ALIASES.items():
        text = text.replace(long_form, short)
    return text


def host_of(url: str) -> str:
    """Last two labels, so uk.linkedin.com and www.linkedin.com count as one site."""
    return ".".join(urlparse(url).netloc.lower().split(":")[0].split(".")[-2:])


def ground_leadership(
    leaders: list[LLMLeader], domain: str, company_name: str | None, pages: list[ExtractedPage], snippets: list[dict],
) -> GroundedLeadership:
    company = normalise(company_name or domain.split(".")[0])
    result = GroundedLeadership()
    seen: set[str] = set()
    for leader in leaders:
        name = normalise(leader.name)
        if name in seen:
            continue
        seen.add(name)
        if len(name.split()) < 2:
            result.rejected.append(Rejection(leader.name, "no full name in the source"))
            continue
        leader = leader.model_copy(update={"role": re.sub(r"\s*(@|\bat\b).*$", "", leader.role).strip()})
        if not _SENIOR_ROLE_RE.search(normalise(leader.role)):
            result.rejected.append(Rejection(leader.name, f"'{leader.role}' is not a leadership role"))
            continue
        member, reason = _from_company_pages(leader, name, company, pages)
        if member is None:
            external, external_reason = _from_search(leader, name, company, snippets)
            member, reason = external, external_reason or reason
        if member is None:
            result.rejected.append(Rejection(leader.name, reason or "name not found in any source"))
            continue
        member.linkedin_url = find_linkedin(leader.name, company, pages, snippets)
        result.accepted.append(member)
        sources = [(p.url, p.text) for p in pages] + [(s["url"], s.get("content", "")) for s in snippets]
        text = next((body for url, body in sources if url == member.source_url), "")
        if quote := _quote_around(text, leader.name, member.role, lead_in=40 if member.source == "first_party" else 0):
            result.evidence.append(EvidenceSnippet(field="leadership", snippet=quote, source_url=member.source_url))
    return result


def _quote_around(text: str, name: str, role: str, lead_in: int) -> str | None:
    """The passage naming this person, preferring a mention that also carries the title."""
    text = " ".join(text.replace("## ", " ").split())  # heading marks are ours, not the page's
    passages = []
    for match in re.finditer(re.escape(name), text, re.IGNORECASE):
        start, end = max(0, match.start() - lead_in), min(len(text), match.end() + 100)
        start = text.rfind(" ", 0, start + 1) + 1 if start else 0
        end = text.find(" ", end) if text.find(" ", end) != -1 else len(text)
        passages.append(text[start:end].strip())
    with_role = [passage for passage in passages if _supported_role(role, normalise(passage)) == role]
    return next(iter(with_role or passages), None)


def _from_company_pages(
    leader: LLMLeader, name: str, company: str, pages: list[ExtractedPage],
) -> tuple[LeadershipMember | None, str | None]:
    reason = None
    for page in sorted(pages, key=lambda p: p.page_type not in _STAFF_PAGE_TYPES):
        text = normalise(page.text)
        for match in re.finditer(rf"\b{re.escape(name)}\b", text):
            before, after = text[: match.start()], text[match.end():]
            role = _supported_role(leader.role, before[-_ROLE_WINDOW:] + " | " + after[:_ROLE_WINDOW])
            if role is None:
                reason = reason or "name found, but not with that role"
                continue
            if page.page_type in _STAFF_PAGE_TYPES:
                if _in_investor_section(before):
                    reason = "listed as an investor or advisor, not staff"
                    continue
            elif not _tied_to_company(company, before, after):
                reason = "likely a customer quote: the page does not tie this person to the company"
                continue
            return LeadershipMember(name=leader.name, role=role, source="first_party", source_url=page.url), None
    return None, reason


def _tied_to_company(company: str, before: str, after: str) -> bool:
    """True for 'Vapi CEO Jane Doe', 'Jane Doe, Vapi CEO' and 'Jane Doe, founder and CEO at Vapi'.

    The company merely being mentioned nearby is not enough: customer quotes do that too.
    """
    name = re.escape(company)
    title = rf"(?:founder|{_C_LEVEL}|president|vp|head|director|general counsel)s?"
    return bool(
        re.search(rf"\b{name} (?:\w+ ){{0,3}}{title} $", before[-80:])
        or re.match(rf" {name} (?:\w+ ){{0,2}}{title}\b", after)
        or re.match(rf" (?:\w+ ){{1,8}}(?:at|of|for) {name}\b", after)
    )


def _from_search(
    leader: LLMLeader, name: str, company: str, snippets: list[dict],
) -> tuple[LeadershipMember | None, str | None]:
    """A single search snippet proves nothing, so two unrelated sites have to agree."""
    urls: dict[str, str] = {}
    role = None
    for snippet in snippets:
        text = normalise(f"{snippet.get('title', '')} | {snippet.get('content', '')}")
        if company not in text or name not in text:
            continue
        for match in re.finditer(rf"\b{re.escape(name)}\b", text):
            window = text[max(0, match.start() - _ROLE_WINDOW): match.end() + _ROLE_WINDOW]
            supported = _supported_role(leader.role, window)
            if supported:
                role = role or supported
                urls.setdefault(host_of(snippet["url"]), snippet["url"])
                break
    if not urls:
        return None, None
    if len(urls) < 2:
        return None, f"only one external source ({next(iter(urls))}), needs two"
    primary, *others = urls.values()
    return (
        LeadershipMember(
            name=leader.name, role=role or leader.role, source="external_search", source_url=primary,
            corroborating_urls=others[:3],
        ),
        None,
    )


def _supported_role(role: str, window: str) -> str | None:
    """Keep only the parts of a title the source backs: 'Founder & CEO' may shrink to 'Founder'."""
    parts = [part.strip() for part in re.split(r"\s*(?:&|,|/|\band\b)\s*", role) if part.strip()]
    # Whole words only: "cto" is a substring of "director". The optional s covers "the three founders".
    kept = [part for part in parts if normalise(part) and re.search(rf"\b{re.escape(normalise(part))}s?\b", window)]
    return " & ".join(kept) or None


def _in_investor_section(before: str) -> bool:
    investors = [m.start() for m in _INVESTOR_SECTION_RE.finditer(before)]
    staff = [m.start() for m in _STAFF_SECTION_RE.finditer(before)]
    return bool(investors) and (not staff or investors[-1] > staff[-1])


def find_linkedin(name: str, company: str, pages: list[ExtractedPage], snippets: list[dict]) -> str | None:
    """A profile URL is used only if a source page or search result ties it to this person."""
    target = normalise(name)
    for page in pages:
        for label, url in page.linkedin_profiles:
            slug = normalise(urlparse(url).path.split("/in/")[-1])
            if target in normalise(label) or target.replace(" ", "") in slug.replace(" ", ""):
                return url
    for snippet in snippets:
        url = snippet.get("url", "")
        if "linkedin.com/in/" not in url:
            continue
        title, content = normalise(snippet.get("title", "")), normalise(snippet.get("content", ""))
        # Profiles are sometimes headed "Jordan D", so a URL spelling the full name also identifies the person.
        named = title.startswith(target) or content.startswith(target) or _slug_name(url) == target.replace(" ", "")
        if named and company in f"{title} {content}":
            return url.split("?")[0]
    return None


def _slug_name(url: str) -> str:
    """'/in/ant-wilson-46179937' -> 'antwilson': the name in a profile URL, without LinkedIn's id suffix."""
    slug = normalise(urlparse(url).path.split("/in/")[-1])
    return "".join(part for part in slug.split() if not any(ch.isdigit() for ch in part))


def ground_evidence(evidence: list[EvidenceSnippet], pages: list[ExtractedPage]) -> list[EvidenceSnippet]:
    """Keep only quotes that really appear on a page, pointing at the page they appear on."""
    sources = {page.url: normalise(f"{page.title} {page.text}") for page in pages}
    verified: list[EvidenceSnippet] = []
    for item in evidence:
        quote = normalise(item.snippet)
        if len(quote) < 6:
            continue
        ordered = sorted(sources.items(), key=lambda source: source[0] != item.source_url)
        for url, text in ordered:
            if quote in text:
                verified.append(item.model_copy(update={"source_url": url}))
                break
    return verified
