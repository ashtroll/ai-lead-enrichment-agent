"""Optional bonus: Tavily search for leadership and LinkedIn profiles.

Without TAVILY_API_KEY every method returns nothing and callers report the step as skipped.
"""
from __future__ import annotations

import asyncio

from app.core.config import Settings
from app.core.logging import get_logger, log_extra

logger = get_logger("agents.search")


class TavilySearchClient:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._client = None
        if settings.tavily_configured:
            from tavily import TavilyClient

            self._client = TavilyClient(api_key=settings.tavily_api_key)

    @property
    def available(self) -> bool:
        return self._client is not None

    async def search_leadership(self, domain: str, company_name: str | None) -> list[dict]:
        name = company_name or domain
        return await self._run([
            {"query": f"{name} ({domain}) founders CEO CTO leadership team", "max_results": 6},
            {"query": f"{name} CEO co-founder announcement", "max_results": 4, "include_domains": [domain]},
            {"query": f"{name} {domain} co-founder interview funding announcement", "max_results": 5},
        ])

    async def search_linkedin(self, people: list[str], company_name: str | None) -> list[dict]:
        return await self._run([
            {"query": f"{person} {company_name or ''}", "max_results": 8, "include_domains": ["linkedin.com/in"]}
            for person in people
        ])

    async def _run(self, queries: list[dict]) -> list[dict]:
        if not self._client or not queries:
            return []
        responses = await asyncio.gather(
            *[asyncio.to_thread(self._client.search, search_depth="basic", **query) for query in queries],
            return_exceptions=True,
        )
        results: dict[str, dict] = {}
        for query, response in zip(queries, responses):
            if isinstance(response, BaseException):  # a failed search must not fail the company
                log_extra(logger, 30, "tavily search failed", query=query["query"], error=str(response)[:200])
                continue
            for item in response.get("results", []):
                if url := item.get("url"):
                    results.setdefault(url, {"url": url, "title": item.get("title") or "", "content": item.get("content") or ""})
        return list(results.values())


def fit_snippets(snippets: list[dict], max_chars: int) -> list[dict]:
    """Share the character budget evenly so the prompt stays under Groq's request cap."""
    if not snippets:
        return []
    each = max_chars // len(snippets)
    return [{**snippet, "content": snippet["content"][:each]} for snippet in snippets]
