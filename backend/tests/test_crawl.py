"""Runs the real Chromium crawler against a local web server that misbehaves on request."""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.crawler import pipeline
from app.crawler.pipeline import crawl_domain, explain_error

FILLER = "Acme builds reusable rockets for space agencies and satellite operators. " * 4


class Site(BaseHTTPRequestHandler):
    pages: dict = {}
    hits: list = []

    def do_GET(self):
        self.hits.append(self.path)
        status, body, delay = self.pages.get(self.path, (404, "gone", 0))
        time.sleep(delay)
        try:
            self.send_response(status)
            self.send_header("Content-Type", "text/plain" if self.path == "/robots.txt" else "text/html")
            self.end_headers()
            self.wfile.write(body.encode())
        except OSError:
            pass  # the browser gave up waiting, as intended

    def log_message(self, *args):
        pass


@pytest.fixture
def site(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(pipeline, "normalize_domain_to_url", lambda domain: base)

    def configure(**pages):
        Site.hits = []
        Site.pages = {"/" + k.replace("home", "").replace("robots", "robots.txt"): v for k, v in pages.items()}

    yield configure
    server.shutdown()


def html(body, *links):
    return f"<html><body><p>{body}</p>{''.join(f'<a href=/{link}>{link}</a>' for link in links)}</body></html>"


def statuses(outcome):
    return {record.url.rsplit("/", 1)[-1] or "home": record.status for record in outcome.page_records}


async def test_one_broken_page_does_not_stop_the_others(site, settings, emitter):
    site(
        home=(200, html(FILLER, "about", "contact", "pricing"), 0), about=(200, html(FILLER), 0),
        pricing=(200, html(FILLER), 4),
    )
    outcome = await crawl_domain("acme.com", settings, emitter)
    found = {record.page_type: record.status for record in outcome.page_records}
    assert found == {"homepage": "fetched", "about": "fetched", "contact": "http_error", "pricing": "timeout"}
    assert [r.http_status_code for r in outcome.page_records if r.page_type == "contact"] == [404]
    assert Site.hits.count("/contact") == 1 and Site.hits.count("/pricing") == 2  # 404 final, timeout retried


async def test_blocked_homepage_is_reported_and_not_retried(site, settings, emitter):
    site(home=(403, "Access denied", 0))
    outcome = await crawl_domain("acme.com", settings, emitter)
    assert outcome.domain_blocked and Site.hits.count("/") == 1


async def test_robots_txt_is_respected(site, settings, emitter):
    site(
        robots=(200, "User-agent: *\nDisallow: /about", 0), home=(200, html(FILLER, "about"), 0),
        about=(200, html(FILLER), 0),
    )
    outcome = await crawl_domain("acme.com", settings, emitter)
    assert statuses(outcome)["about"] == "blocked" and "/about" not in Site.hits


async def test_empty_site_yields_no_pages(site, settings, emitter):
    site(home=(200, "<html><body></body></html>", 0))
    outcome = await crawl_domain("acme.com", settings, emitter)
    assert outcome.extracted_pages == [] and outcome.page_records[0].status == "no_content"


async def test_missing_email_triggers_follow_up_to_privacy_page(site, settings, emitter):
    site(
        home=(200, html(FILLER, "about", "privacy"), 0), about=(200, html(FILLER), 0),
        privacy=(200, html(FILLER + " Contact privacy@acme.com"), 0),
    )
    outcome = await crawl_domain("acme.com", settings, emitter)
    legal = [p for p in outcome.extracted_pages if p.page_type == "legal"][0]
    assert legal.emails_found == ["privacy@acme.com"] and legal.text == ""


async def test_spent_budget_still_keeps_leadership_from_follow_ups(site, settings, emitter):
    settings.max_total_content_chars = 300
    site(
        home=(200, html(FILLER, "about", "press"), 0), about=(200, html(FILLER), 0),
        press=(200, html(FILLER * 5 + " Jane Doe, CEO of Acme, said so. " + FILLER * 5), 0),
    )
    outcome = await crawl_domain("acme.com", settings, emitter)
    press = [p for p in outcome.extracted_pages if p.page_type == "press"][0]
    assert "Jane Doe, CEO of Acme" in press.text and len(press.text) < 600


async def test_client_rendered_content_is_read(site, settings, emitter):
    script = f"<html><body><script>document.body.innerHTML = '<h1>Rendered</h1><p>{FILLER}</p>'</script></body></html>"
    site(home=(200, script, 0))
    outcome = await crawl_domain("acme.com", settings, emitter)
    assert "## Rendered" in outcome.extracted_pages[0].text


@pytest.mark.parametrize("raw,expected", [
    ("network:Page.goto: net::ERR_NAME_NOT_RESOLVED at https://x", "this domain does not exist or has no website"),
    ("network:Page.goto: net::ERR_CONNECTION_REFUSED at https://x", "connection failed (ERR_CONNECTION_REFUSED)"),
    ("http_404", "the site answered HTTP 404"), ("blocked:HTTP 403", "the site blocked access (HTTP 403)"),
    ("disallowed_by_robots_txt", "robots.txt does not allow this page"),
])
def test_errors_are_readable(raw, expected):
    assert explain_error(raw) == expected
