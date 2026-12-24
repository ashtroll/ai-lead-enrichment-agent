import json
from types import SimpleNamespace

import groq
import httpx
import pytest

from app.extraction import groq_client
from app.extraction.groq_client import GroqExtractor, parse_and_validate, reduce_payload
from app.extraction.pricing import estimate_cost_usd

VALID = json.dumps({
    "company_name": "Acme", "overview": "Acme builds rockets. It sells them.", "target_audience": "Space agencies",
    "contact_emails": [], "leadership": [], "evidence": [],
})


def reply(content):
    usage = SimpleNamespace(prompt_tokens=1000, completion_tokens=200)
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))], usage=usage)


def api_error(status, message="error", headers=None):
    response = httpx.Response(status, headers=headers, request=httpx.Request("POST", "https://groq.test"))
    return groq.APIStatusError(message, response=response, body=None)


@pytest.fixture
def run(settings, emitter, make_page, monkeypatch):
    """Runs one extraction against scripted responses. Returns (result, requests made, seconds slept)."""
    async def _run(*script, pages=None):
        extractor = GroqExtractor(settings)
        requests, sleeps, steps = [], [], iter(script)

        def create(**kwargs):
            requests.append(kwargs)
            step = next(steps)
            if isinstance(step, Exception):
                raise step
            return step

        async def sleep(seconds):
            sleeps.append(seconds)

        extractor._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        monkeypatch.setattr(groq_client.asyncio, "sleep", sleep)
        result = await extractor.extract("acme.com", pages or [make_page("Acme builds rockets.")], emitter, "job-1")
        return result, requests, sleeps

    return _run


async def test_success_uses_strict_schema_and_records_real_tokens(run):
    result, requests, _ = await run(reply(VALID))
    assert result.payload.company_name == "Acme"
    assert requests[0]["response_format"]["json_schema"]["strict"] is True
    usage = result.usage_records[0]
    assert (usage.input_tokens, usage.output_tokens) == (1000, 200)
    assert usage.estimated_cost_usd == pytest.approx((1000 * 0.33 + 200 * 0.71) / 1e6)


@pytest.mark.parametrize("bad", ["{not json", '{"leadership": "nobody"}', ""])
async def test_invalid_output_gets_one_correction(run, bad):
    result, requests, _ = await run(reply(bad), reply(VALID))
    assert result.payload is not None
    assert len(requests) == 2 and "failed schema validation" in requests[1]["messages"][-1]["content"]
    assert [u.call_type for u in result.usage_records] == ["extraction", "correction"]


async def test_output_invalid_twice_is_reported_not_invented(run):
    result, requests, _ = await run(reply("nope"), reply("still nope"))
    assert result.payload is None and "after correction" in result.error and len(requests) == 2


async def test_oversized_request_is_shrunk_not_repeated(run, make_page):
    pages = [make_page("A" * 500, "about"), make_page("P" * 500, "pricing", "https://acme.com/pricing")]
    result, requests, _ = await run(api_error(413, "Request too large"), reply(VALID), pages=pages)
    first, second = (r["messages"][1]["content"] for r in requests)
    assert result.payload is not None
    assert "P" * 500 in first and "P" * 500 not in second and "A" * 500 in second


async def test_rate_limit_waits_as_long_as_groq_asks(run):
    result, _, sleeps = await run(api_error(429, headers={"retry-after": "7"}), reply(VALID))
    assert result.payload is not None and sleeps == [8.0]


async def test_exhausted_quota_switches_model_and_bills_the_right_one(run):
    result, requests, sleeps = await run(api_error(429, headers={"retry-after": "3600"}), reply(VALID))
    assert [r["model"] for r in requests] == ["openai/gpt-oss-120b", "openai/gpt-oss-20b"] and sleeps == []
    assert result.usage_records[-1].model == "openai/gpt-oss-20b"
    assert result.usage_records[-1].estimated_cost_usd == estimate_cost_usd("openai/gpt-oss-20b", 1000, 200)


async def test_exhausted_quota_on_both_models_is_reported(run):
    long_wait = {"retry-after": "3600"}
    result, requests, _ = await run(api_error(429, headers=long_wait), api_error(429, headers=long_wait))
    assert result.payload is None and "resets in 60 min" in result.error and len(requests) == 2


async def test_server_error_is_retried_then_reported(run):
    result, requests, _ = await run(api_error(500), api_error(502))
    assert result.payload is None and "server error" in result.error and len(requests) == 2


async def test_auth_error_is_not_retried_and_leaks_nothing(run):
    result, requests, _ = await run(api_error(401, "Invalid API Key for org_abc123"))
    assert len(requests) == 1 and "org_abc123" not in result.error


async def test_falls_back_when_model_lacks_json_schema(run):
    result, requests, _ = await run(api_error(400, "response_format json_schema is not supported"), reply(VALID))
    assert result.payload is not None and requests[1]["response_format"] == {"type": "json_object"}


async def test_missing_key_is_reported(settings, emitter, make_page):
    settings.groq_api_key = None
    result = await GroqExtractor(settings).extract("acme.com", [make_page("x")], emitter, "job-1")
    assert "GROQ_API_KEY" in result.error


def test_reduction_order_keeps_about_page_longest(make_page):
    pages = [make_page("a" * 4000, "about"), make_page("b" * 4000, "pricing"), make_page("c" * 4000, "product")]
    snippets = [{"url": str(i), "content": "x"} for i in range(9)]
    seen = []
    state = (pages, snippets)
    while state := reduce_payload(*state):
        seen.append(([p.page_type for p in state[0]], len(state[1]), len(state[0][0].text)))
    assert seen[:3] == [(["about", "pricing", "product"], n, 4000) for n in (6, 4, 3)]
    assert seen[3:5] == [(["about", "pricing"], 3, 4000), (["about"], 3, 4000)]
    assert seen[-1] == (["about"], 3, 1200)


def test_unknown_model_has_no_made_up_price():
    assert estimate_cost_usd("some/other-model", 1000, 1000) is None


def test_blank_strings_become_missing():
    payload, _ = parse_and_validate(VALID.replace("Space agencies", "N/A"))
    assert payload.target_audience is None
