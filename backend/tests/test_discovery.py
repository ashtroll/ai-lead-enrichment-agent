import pytest

from app.core.exceptions import DomainValidationError
from app.crawler.discovery import (
    classify_link, extract_internal_links, select_follow_up_pages, select_pages_to_crawl, url_key, validate_domain,
)


@pytest.mark.parametrize("raw", ["postman.com", " https://www.Postman.com/pricing?x=1 ", "http://postman.com"])
def test_domain_input_is_normalised(raw):
    assert validate_domain(raw) == "postman.com"


@pytest.mark.parametrize("raw", ["", "localhost", "not a domain", "javascript:alert(1)", "-bad.com", "127.0.0.1"])
def test_invalid_domains_are_rejected(raw):
    with pytest.raises(DomainValidationError):
        validate_domain(raw)


@pytest.mark.parametrize("path,expected", [
    ("/about", "about"), ("/company/about-postman/", "about"), ("/company", "about"),
    ("/company/contact-us/", "contact"), ("/our-team", "team"), ("/about/leadership", "team"),
    ("/pricing", "pricing"), ("/privacy-policy", "legal"),
    # Regressions: these contain "manage-ment" and "team-s" but are product pages full of customer quotes.
    ("/solutions/api-lifecycle-management", "product"), ("/solutions/innovation-teams", "product"),
    ("/customers/about-acme", "other"), ("/blog/our-team", "other"), ("/jp/company/about-postman/", "other"), ("/", "other"),
])
def test_links_are_classified_by_whole_path_segments(path, expected):
    assert classify_link(f"https://acme.com{path}")[0] == expected


def test_link_extraction_stays_internal_and_removes_duplicates():
    html = """
      <a href="/about">About</a> <a href="https://www.acme.com/about/">About again</a> <a href="/about?ref=nav">x</a>
      <a href="https://evil.com/about">Other site</a> <a href="mailto:hi@acme.com">Mail</a> <a href="/deck.pdf">PDF</a>
    """
    links = extract_internal_links(html, "https://acme.com")
    assert [url_key(link.url) for link in links] == ["acme.com/about"]


def test_first_pass_takes_one_page_per_type_and_respects_the_budget():
    html = "".join(f'<a href="{p}">x</a>' for p in ("/pricing", "/plans", "/product", "/contact", "/about", "/team"))
    links = extract_internal_links(html, "https://acme.com")
    assert [link.page_type for link in select_pages_to_crawl(links, 8)] == ["team", "about", "contact", "pricing", "product"]
    assert [link.page_type for link in select_pages_to_crawl(links, 3)] == ["team", "about"]


def test_follow_ups_only_target_what_is_missing():
    links = extract_internal_links('<a href="/privacy">x</a><a href="/press">x</a>', "https://acme.com")
    assert [p.page_type for p in select_follow_up_pages(links, set(), False, True, 5)] == ["legal"]
    assert [p.page_type for p in select_follow_up_pages(links, set(), True, False, 5)] == ["press"]
    assert select_follow_up_pages(links, set(), False, False, 5) == []
    assert select_follow_up_pages(links, {"acme.com/privacy"}, False, True, 5) == []
    assert select_follow_up_pages(links, set(), True, True, 0) == []
