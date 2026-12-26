# ScoutAI

**Autonomous company intelligence.** Give ScoutAI a list of company domains. It reads each website in a real browser, decides which pages matter, extracts a structured profile with Groq, checks the result against the pages it came from, and searches the web only for what is still missing.

For every company you get a two-sentence overview, the target audience, public contact emails, leadership (name, role, LinkedIn where discoverable) and a confidence score from 0 to 1. Every claim carries its source.

A real result for `postman.com`, `supabase.com` and `vapi.ai` is in [`output/output.json`](output/output.json).

![A company profile, with the source of each claim beside it](docs/images/company.png)

## What makes it more than a scraper

- **It looks for what is missing.** The first pass reads the best page of each type. If there is no email or team page, it follows further links. If there is no leadership, it searches the web, then opens any company page the search found.
- **It does not trust the model.** Each person must appear, with that title, in a source that ties them to the company. Customer testimonials, investors and invented names are rejected, and the rejection is logged.
- **A search snippet is not proof.** Someone found only on other sites needs two independent ones that agree, and is labelled `external_search`.
- **Confidence is calculated, not self-reported.** It is a sum of what was found and how well it is backed. The dashboard shows the parts.
- **One bad domain never stops the rest.** Every company ends as `success`, `partial`, `failed`, `blocked` or `no_content`, with a reason.

## Where to find each requirement

| Requirement | Code |
| --- | --- |
| Headless browsing, subpage discovery | [`crawler/browser.py`](backend/app/crawler/browser.py), [`crawler/discovery.py`](backend/app/crawler/discovery.py) |
| Cleaning before the LLM, no raw HTML | [`crawler/content.py`](backend/app/crawler/content.py) |
| Strict structured output, Pydantic | [`extraction/prompts.py`](backend/app/extraction/prompts.py), [`schemas/company.py`](backend/app/schemas/company.py) |
| Timeouts, 404s, blockers, rate limits | [`crawler/browser.py`](backend/app/crawler/browser.py), [`extraction/groq_client.py`](backend/app/extraction/groq_client.py), [`services/job_service.py`](backend/app/services/job_service.py) |
| Bonus: web search and agent loop | [`agents/`](backend/app/agents) |
| Bonus: tokens and cost per domain | [`extraction/pricing.py`](backend/app/extraction/pricing.py), [`services/usage_service.py`](backend/app/services/usage_service.py) |

## Stack

| Part | Choice |
| --- | --- |
| Crawling | Playwright (Chromium), BeautifulSoup for cleaning |
| Extraction | Groq (`openai/gpt-oss-120b`, falling back to `gpt-oss-20b`), strict JSON Schema, Pydantic v2 |
| Search (optional) | Tavily |
| Backend | Python 3.12, FastAPI, server-sent events, SQLAlchemy, SQLite |
| Frontend | React, TypeScript, Vite, Tailwind CSS |

How the pieces fit together, and why, is in [docs/architecture.md](docs/architecture.md).

## Setup

You need Python 3.12, Node 20.19 or newer, and a [Groq API key](https://console.groq.com/keys). A [Tavily key](https://tavily.com) is optional; without it the web search step is skipped and reported as skipped.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium

cp .env.example .env               # then set GROQ_API_KEY, and TAVILY_API_KEY if you have one
```

## Run it

**Command line** (from `backend/`):

```bash
python -m app.cli run postman.com supabase.com vapi.ai
python -m app.cli run --domains-file domains.txt --output results.json
```

This writes `output/output.json` unless you pass `--output`.

**Dashboard** (two terminals):

```bash
cd backend && uvicorn app.main:app --port 8000
cd frontend && npm install && npm run dev
```

Open http://localhost:5173. API documentation is at http://localhost:8000/docs. On Windows, run uvicorn without `--reload`: reload mode uses an event loop that cannot start Playwright's browser.

**Tests** (from `backend/`):

```bash
pytest
```

The tests need no keys and no internet. The crawler tests drive real Chromium against a local server that returns 404s, 403s, slow responses and empty pages. The Groq tests script invalid JSON, oversized requests, rate limits and exhausted quota.

## Output

```jsonc
{
  "domain": "postman.com",
  "company_name": "Postman",
  "overview": "Two sentences.",
  "target_audience": "Who buys or uses it.",
  "contact_emails": ["info@postman.com"],
  "leadership": [
    {
      "name": "Abhinav Asthana",
      "role": "CEO & Co-Founder",
      "linkedin_url": "https://www.linkedin.com/in/abhinavasthana",
      "source": "first_party",          // or "external_search"
      "source_url": "https://postman.com/company/about-postman/",
      "corroborating_urls": []          // the other agreeing sites, for external_search
    }
  ],
  "confidence_score": 1.0,
  "source_urls": ["..."],
  "evidence": [{ "field": "overview", "snippet": "Exact quote", "source_url": "..." }],
  "missing_fields": [],
  "processing_status": "success",       // partial, failed, blocked, no_content
  "error_reason": null,
  "external_search_used": false,
  "extraction_timestamp": "2026-12-25T00:00:00Z"
}
```

Missing information is `null` or an empty list. It is never filled with a guess.

| Confidence comes from | Points |
| --- | --- |
| Overview | 0.25, or half without an exact supporting quote |
| Target audience | 0.20, or half without an exact supporting quote |
| Contact email on the company's domain | 0.15 |
| Leadership | 0.30 if named on the company site, 0.20 if only on other sites |
| LinkedIn profiles | 0.10, in proportion to how many leaders have one |

## Tokens and cost

Token counts are the ones Groq returns with each response. Groq does not return a price, so cost is an estimate: tokens multiplied by the list prices in [`pricing.py`](backend/app/extraction/pricing.py). A model without a listed price shows no cost instead of a guess. Failed calls are recorded too. The command line prints tokens and estimated cost for each company and a total for the run; the dashboard shows the same figures.

The run behind the included `output.json` took 93 seconds and made 5 successful calls to `openai/gpt-oss-120b`: 18,848 input and 3,971 output tokens, about **$0.0090** for three companies. A sixth call was rate limited, and the agent waited and tried again.

## Known limitations

- **Groq's free tier is tight.** It allows 8,000 tokens a minute and 200,000 a day per model, so companies run one at a time and the agent sometimes waits. When the main model's daily quota is gone it uses the smaller fallback model, which writes plainer summaries.
- **Page text is capped** at about 14,000 characters per company to fit that limit, so details deep in a long page can be missed.
- **Numbered pages count as one page.** `/team?page=2` is treated as `/team`. The crawler cannot loop through page numbers, but a team list split over several pages is read only from the first.
- **Bot protection is respected, not bypassed.** Such sites are reported as `blocked`.
- **Grounding checks text, not truth.** It proves that a source says something. If the source is out of date, so is the profile.
- **Third-party corroboration is imperfect.** Two directory sites may have copied each other, which is why those people score lower and are labelled.
- **Emails** are limited to the company's own domain, and may include role addresses such as `abuse@`.
- **Common names** can hide a LinkedIn profile: a link is used only if the profile also mentions the company.
- **One server process.** Jobs run inside the API process and do not survive a restart; they are then marked as interrupted.

## Project layout

```
backend/app/
  crawler/      browser, link choice, cleaning, robots.txt
  extraction/   Groq client, prompt and schema, grounding, pricing
  agents/       the research loop and web search
  services/     jobs, queries, exports
  api/          FastAPI routes and the event stream
  cli.py        command line
backend/tests/
frontend/src/   dashboard
docs/           architecture
output/         the generated output.json
```
