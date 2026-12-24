# Architecture

## Flow for one company

```mermaid
flowchart TD
    A[Domain] --> B[Homepage in Chromium]
    B --> C[Classify internal links, open the best page of each type]
    C --> D{Email and team page found?}
    D -- no --> E[Follow contact, privacy, team or press links]
    D -- yes --> F
    E --> F[Groq: strict JSON Schema, then Pydantic]
    F --> G[Check people and quotes against the page text]
    G --> H{Leadership found?}
    H -- no --> I[Web search]
    I --> J[Open company pages the search found]
    J --> K[Second Groq call, only for leadership]
    K --> G2[Check again]
    H -- yes --> L
    G2 --> L[Look up missing LinkedIn profiles]
    L --> M[Score, classify, save]
```

The CLI and the API both call `services/job_service.run_job`, so they behave the same. Every step emits an event. The CLI prints it, and the API stores it and streams it to the dashboard. Nothing in the live view is simulated.

## Decisions

**Links are matched by whole path segments.** An earlier version matched substrings, so `/solutions/api-lifecycle-management` counted as a management page. That put pages full of customer quotes first and pushed the About page out of the budget.

**Emails are collected in code, not by the model.** They usually sit in the footer, which cleaning removes, so they are harvested before that. This is exact, costs no tokens, and records the page each address came from. Privacy pages are opened only as a fallback for emails.

**The model has a narrow job.** Its schema has no field for confidence, status, or whether a source is first-party. Code works those out, so the model cannot invent them.

**Grounding (`extraction/grounding.py`).** Prompts reduce invention but do not prevent it. While building this, the model listed customers quoted on Supabase's and Vapi's homepages as executives. Supabase's company page also lists individual investors with titles such as "Vercel Founder". The rules that came out of this:

- The name must appear near a matching title. Unsupported parts of a title are dropped.
- On About and Team pages that is enough, unless the name sits in an investor section.
- On any other company page, the text must tie the person to the company, as in "CEO at Vapi".
- People found only on other sites need two different sites.
- A LinkedIn URL is used only if a source gives it and it matches both the person and the company.

**Two calls instead of one large one.** The leadership lookup sends only new text, which keeps each request under Groq's 8,000 token limit.

## When things go wrong

| Problem | Response |
| --- | --- |
| Page times out or returns 5xx | Retry with exponential backoff, then record it and carry on |
| Page returns 404 | Record it, no retry |
| 403, CAPTCHA or robots.txt rule | Record as blocked, never bypassed |
| Request too large (413) | Drop the least useful content first; About and Team pages go last |
| Rate limited (429) | Wait as long as Groq asks |
| Daily quota used up | Switch to the fallback model, or fail with the reset time |
| Invalid JSON or schema | One correction request containing the validation errors, then fail |
| Model lacks JSON Schema support | Use JSON mode with the schema in the prompt |
| Leadership lookup fails | Keep everything else and mark the company `partial` |
| Unexpected exception | Record that company as `failed` and continue with the next |

Provider errors are reduced to a short reason before they are stored, because the raw text includes the account's organisation ID.

## Data and streaming

SQLite holds jobs, companies, pages, model calls and events. The event stream reads from the database, and an in-process signal only says that there is something new. A page opened halfway through a job therefore shows the full history with no gaps or duplicates. The company list and exports show the latest run per domain, while older runs stay in the database.

## Scaling this up

In order: replace the in-process job slot with a queue and workers, move to PostgreSQL, share a token budget between workers, and cache pages between runs. None of it is needed at this size.
