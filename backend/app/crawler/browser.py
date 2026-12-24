"""Playwright-driven page fetching: the only place that touches a real browser.

Handles JS-rendered pages, navigation timeouts, retries with exponential
backoff, and bot-block detection. Concurrency is capped with a semaphore so
we never open more than `max_concurrent_pages` tabs on a single domain.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

from playwright.async_api import Browser, BrowserContext, Page, TimeoutError as PlaywrightTimeoutError, async_playwright

from app.core.config import Settings
from app.core.exceptions import CrawlBlockedError
from app.core.logging import get_logger, log_extra
from app.crawler.content import looks_like_bot_block
from app.crawler.robots import is_allowed

logger = get_logger("crawler.browser")


@dataclass
class PageFetchResult:
    url: str
    html: str
    status_code: int | None
    ok: bool
    error: str | None = None


class BrowserSession:
    """Wraps one Playwright browser + one context (one simulated visitor) per domain crawl."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._playwright = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._semaphore = asyncio.Semaphore(settings.max_concurrent_pages)

    async def __aenter__(self) -> "BrowserSession":
        self._playwright = await async_playwright().start()
        self._browser = await self._playwright.chromium.launch(headless=True)
        self._context = await self._browser.new_context(
            user_agent=self.settings.user_agent,
            viewport={"width": 1366, "height": 900},
        )
        # We only read text, so skip heavy assets: faster for us, lighter on the site.
        await self._context.route(
            "**/*",
            lambda route: route.abort()
            if route.request.resource_type in ("image", "media", "font")
            else route.continue_(),
        )
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if self._context:
            await self._context.close()
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()

    async def fetch(self, url: str, base_url: str) -> PageFetchResult:
        assert self._context is not None

        if self.settings.respect_robots_txt:
            allowed = await is_allowed(base_url, url, self.settings.user_agent)
            if not allowed:
                log_extra(logger, 20, "robots.txt disallows URL", url=url)
                return PageFetchResult(url=url, html="", status_code=None, ok=False, error="disallowed_by_robots_txt")

        async with self._semaphore:
            return await self._fetch_with_retries(url)

    async def _fetch_with_retries(self, url: str) -> PageFetchResult:
        last_error: str | None = None
        attempts = self.settings.max_retries + 1
        for attempt in range(1, attempts + 1):
            page: Page | None = None
            status_code: int | None = None
            try:
                page = await self._context.new_page()
                response = await page.goto(
                    url,
                    timeout=self.settings.page_navigation_timeout_ms,
                    wait_until="domcontentloaded",
                )
                # Give client-rendered content a brief, bounded moment to settle.
                try:
                    await page.wait_for_load_state("networkidle", timeout=4000)
                except PlaywrightTimeoutError:
                    pass

                # page.content() has no timeout of its own and can hang on a page that keeps navigating.
                html = await asyncio.wait_for(page.content(), timeout=10)
                status_code = response.status if response else None

                if status_code and status_code >= 400:
                    if status_code in (403, 429, 503) or looks_like_bot_block(html, status_code):
                        raise CrawlBlockedError(f"HTTP {status_code}")
                    failure = PageFetchResult(
                        url=url, html=html, status_code=status_code, ok=False, error=f"http_{status_code}",
                    )
                    if status_code < 500 or attempt >= attempts:
                        return failure  # a 404 will not fix itself; a server error might
                    last_error = failure.error
                elif looks_like_bot_block(html, status_code):
                    raise CrawlBlockedError("bot_block_heuristic_matched")
                else:
                    return PageFetchResult(url=url, html=html, status_code=status_code, ok=True)

            except CrawlBlockedError as exc:
                log_extra(logger, 30, "blocked", url=url, reason=str(exc))
                return PageFetchResult(url=url, html="", status_code=status_code, ok=False, error=f"blocked:{exc}")

            except (PlaywrightTimeoutError, TimeoutError):
                last_error = f"timeout:no response within {self.settings.page_navigation_timeout_ms} ms"
                log_extra(logger, 30, "navigation timeout", url=url, attempt=attempt)
            except Exception as exc:  # noqa: BLE001 - network/browser errors are numerous and non-exhaustive
                # Playwright appends a multi-line call log; the first line carries the cause.
                last_error = f"network:{str(exc).splitlines()[0]}" if str(exc) else type(exc).__name__
                log_extra(logger, 30, "fetch error", url=url, attempt=attempt, error=last_error)
            finally:
                if page is not None:
                    await page.close()

            if last_error and "ERR_NAME_NOT_RESOLVED" in last_error:
                break  # the domain does not exist; waiting will not change that
            if attempt < attempts:
                await asyncio.sleep(self.settings.retry_backoff_base_seconds * (2 ** (attempt - 1)))

        return PageFetchResult(url=url, html="", status_code=None, ok=False, error=last_error or "unknown_error")
