import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.agents import research_loop
from app.agents.research_loop import first_two_sentences, run_domain_research
from app.crawler.pipeline import CrawlOutcome
from app.extraction.groq_client import ExtractionResult
from app.main import app
from app.schemas.company import CompanyProfile, EvidenceSnippet, LLMExtractionPayload, LLMLeader
from app.schemas.usage import UsageRecord
from app.services import job_service
from app.services.company_service import list_companies
from app.services.export_service import companies_to_csv, companies_to_output_json

TEXT = "Acme builds rockets for space agencies. Jane Doe, CEO of Acme."


class Extractor:
    def __init__(self, *results):
        self.results, self.calls = iter(results), []

    async def extract(self, domain, pages, emitter, job_id, search_snippets=None):
        self.calls.append(search_snippets)
        return next(self.results)


class Search:
    def __init__(self, leadership=(), linkedin=(), available=True):
        self.available, self.leadership, self.linkedin, self.used = available, list(leadership), list(linkedin), []

    async def search_leadership(self, domain, name):
        self.used.append("leadership")
        return self.leadership

    async def search_linkedin(self, people, name):
        self.used.append("linkedin")
        return self.linkedin


def extracted(leaders=(), error=None):
    payload = None if error else LLMExtractionPayload(
        company_name="Acme", overview="Acme builds rockets. They fly.", target_audience="Space agencies",
        leadership=[LLMLeader(name=n, role=r) for n, r in leaders],
        evidence=[EvidenceSnippet(field="overview", snippet="Acme builds rockets", source_url="https://acme.com/about")],
    )
    return ExtractionResult(payload=payload, usage_records=[], error=error)


@pytest.fixture
def research(settings, emitter, make_page, monkeypatch):
    async def _run(extractor, search, crawl=None):
        default = CrawlOutcome("acme.com", "https://acme.com")
        default.extracted_pages = [make_page(TEXT, emails_found=["info@acme.com"])]

        async def fake_crawl(*_):
            return crawl or default

        monkeypatch.setattr(research_loop, "crawl_domain", fake_crawl)
        return (await run_domain_research("acme.com", settings, emitter, "j", extractor, search)).profile

    return _run


async def test_complete_company_is_success(research):
    search = Search(linkedin=[{"url": "https://linkedin.com/in/jdoe", "title": "Jane Doe - Acme", "content": ""}])
    profile = await research(Extractor(extracted([("Jane Doe", "CEO")])), search)
    assert profile.processing_status == "success" and profile.missing_fields == []
    assert profile.leadership[0].linkedin_url == "https://linkedin.com/in/jdoe"
    assert profile.confidence_score == 0.9  # audience has no verified quote
    assert search.used == ["linkedin"]  # leadership was already known, so it is not searched for


async def test_missing_leadership_triggers_search_and_stays_empty_if_unproven(research):
    search = Search(leadership=[{"url": "https://a.com/x", "title": "", "content": "Bob Poe, CEO of Acme"}])
    extractor = Extractor(extracted(), extracted([("Bob Poe", "CEO")]))
    profile = await research(extractor, search)
    assert len(extractor.calls) == 2 and profile.leadership == []
    assert profile.processing_status == "partial" and "leadership" in profile.error_reason


async def test_failed_leadership_lookup_keeps_the_rest(research):
    search = Search(leadership=[{"url": "https://a.com/x", "title": "", "content": "x"}])
    profile = await research(Extractor(extracted(), extracted(error="rate limited (HTTP 429)")), search)
    assert profile.overview and profile.processing_status == "partial" and "429" in profile.error_reason


async def test_works_without_search_key(research, events):
    profile = await research(Extractor(extracted()), Search(available=False))
    assert profile.processing_status == "partial" and not profile.external_search_used
    assert any("skipped" in event.message for event in events)


async def test_extraction_failure_keeps_emails(research):
    profile = await research(Extractor(extracted(error="Groq server error (HTTP 500)")), Search())
    assert profile.processing_status == "failed" and profile.contact_emails == ["info@acme.com"]
    assert profile.confidence_score == 0.0


@pytest.mark.parametrize("crawl_fields,expected", [
    ({"domain_blocked": True, "domain_error": "blocked:HTTP 403"}, "blocked"),
    ({"domain_error": "network:ERR_NAME_NOT_RESOLVED"}, "failed"),
    ({}, "no_content"),
])
async def test_unreadable_site_never_reaches_the_llm(research, crawl_fields, expected):
    extractor = Extractor()
    profile = await research(extractor, Search(), CrawlOutcome("acme.com", "https://acme.com", **crawl_fields))
    assert profile.processing_status == expected and extractor.calls == []


async def test_page_without_company_facts_is_not_called_partial(research, make_page):
    crawl = CrawlOutcome("acme.com", "https://acme.com", extracted_pages=[make_page("This domain is parked. " * 9)])
    empty = ExtractionResult(payload=LLMExtractionPayload(), usage_records=[])
    profile = await research(Extractor(empty), Search(available=False), crawl)
    assert profile.processing_status == "no_content" and profile.confidence_score == 0.0


async def test_tokens_and_cost_are_reported_for_each_company(research, events):
    result = extracted([("Jane Doe", "CEO")])
    result.usage_records = [
        UsageRecord(id=str(n), model="m", call_type="extraction", input_tokens=1000, output_tokens=200,
                    estimated_cost_usd=0.001) for n in range(2)
    ]
    await research(Extractor(result), Search(available=False))
    usage = next(event for event in events if event.stage == "tracking_cost")
    assert usage.message == "Groq usage: 2,400 tokens (2,000 in, 400 out), estimated $0.0020"


def test_overview_is_limited_to_two_sentences():
    assert first_two_sentences("One is v2.0 now. Two. Three.") == "One is v2.0 now. Two."


@pytest.fixture
def fake_research(monkeypatch):
    async def run(domain, settings, emitter, job_id, extractor, search_client):
        if domain == "crash.com":
            raise RuntimeError("boom")
        emitter.emit("saving_results", "Saving", domain=domain)
        profile = CompanyProfile(domain=domain, company_name="Zoë, Inc", processing_status="success", confidence_score=0.8)
        usage = UsageRecord(id=f"{job_id}{domain}", domain=domain, model="m", call_type="extraction", input_tokens=10,
                            output_tokens=5, total_tokens=15, estimated_cost_usd=0.001)
        return SimpleNamespace(profile=profile, page_records=[], usage_records=[usage])

    monkeypatch.setattr(job_service, "run_domain_research", run)


async def test_one_crashing_domain_does_not_affect_the_others(session, settings, fake_research):
    domains = ["a.com", "crash.com", "not a domain", "b.com"]
    job = job_service.create_job(session, domains)
    profiles = await job_service.run_job(session, job.id, domains, settings=settings)
    assert [p.processing_status for p in profiles] == ["success", "failed", "failed", "success"]
    assert job_service.get_job(session, job.id).status == "completed"


async def test_exports_hold_only_the_latest_run_per_domain(session, settings, fake_research):
    for _ in range(2):
        job = job_service.create_job(session, ["a.com"])
        await job_service.run_job(session, job.id, ["a.com"], settings=settings)
    rows = list_companies(session)
    assert [c["domain"] for c in json.loads(companies_to_output_json(rows))] == ["a.com"]
    assert "Zoë, Inc" in companies_to_csv(rows)


def test_api_runs_a_job_and_streams_every_event_once(session, fake_research):
    with TestClient(app) as client:
        created = client.post("/api/jobs", json={"domains": ["https://a.com/x", "a.com", "crash.com"]})
        assert created.status_code == 201 and created.json()["domains"] == ["a.com", "crash.com"]
        job_id = created.json()["job_id"]
        body = client.get(f"/api/jobs/{job_id}/events").text
        ids = [line for line in body.splitlines() if line.startswith("id:")]
        assert len(ids) == len(set(ids)) >= 4 and "event: done" in body

        job = client.get(f"/api/jobs/{job_id}").json()
        assert job["status"] == "completed" and job["completed_at"].endswith("+00:00")
        dashboard = client.get("/api/dashboard").json()
        assert dashboard["status_counts"] == {"success": 1, "failed": 1} and dashboard["usage"]["total_tokens"] == 15
        usage = client.get("/api/usage").json()
        assert usage["by_domain"][0]["domain"] == "a.com" and usage["events"]
        company = client.get("/api/companies", params={"search": "A.COM"}).json()[0]
        assert client.get(f"/api/companies/{company['id']}").json()["domain"] == "a.com"
        for path in ("output.json", "companies.csv", f"company/{company['id']}.json"):
            assert "attachment" in client.get(f"/api/export/{path}").headers["content-disposition"]


def test_api_rejects_bad_input(session):
    with TestClient(app) as client:
        response = client.post("/api/jobs", json={"domains": ["a.com", "nope"]})
        assert response.status_code == 422 and "nope" in response.json()["detail"]["domains"]
        assert client.post("/api/jobs", json={"domains": []}).status_code == 422
        assert client.get("/api/jobs/missing").status_code == 404
        assert client.get("/api/companies/missing").status_code == 404


def test_jobs_cut_off_by_a_restart_are_closed_but_cli_jobs_are_not(session):
    job = job_service.create_job(session, ["a.com"])
    cli_job = job_service.create_job(session, ["a.com"], runner="cli")
    with TestClient(app) as client:
        assert client.get(f"/api/jobs/{cli_job.id}").json()["status"] == "pending"
        assert client.get(f"/api/jobs/{job.id}").json()["status"] == "failed"
