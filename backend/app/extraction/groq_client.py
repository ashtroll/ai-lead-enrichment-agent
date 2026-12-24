"""Groq structured extraction: schema-constrained call, Pydantic validation, one correction.

- Strict `json_schema` output is attempted first. If the model rejects that parameter we fall
  back to `json_object` for the rest of the process.
- Output is always validated with Pydantic. Invalid output gets one corrective round-trip, then
  the failure is reported.
- Each kind of API failure gets its own response: too large -> shrink, rate limited -> wait as
  long as Groq asks or switch model, server error -> back off, anything else -> stop.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import time
import uuid
from dataclasses import dataclass

from groq import APIConnectionError, APIStatusError, Groq
from pydantic import ValidationError

from app.core.config import Settings
from app.core.events import ProgressEmitter
from app.core.logging import get_logger, log_extra
from app.crawler.content import ExtractedPage
from app.crawler.discovery import page_type_priority
from app.extraction.pricing import estimate_cost_usd
from app.extraction.prompts import SYSTEM_PROMPT, build_correction_prompt, build_user_prompt, extraction_json_schema
from app.schemas.company import LLMExtractionPayload
from app.schemas.usage import UsageRecord

logger = get_logger("extraction.groq")

_MAX_REDUCTIONS = 4
_MIN_SINGLE_PAGE_CHARS = 1200
_MAX_RATE_LIMIT_WAIT_SECONDS = 90.0
_MAX_RATE_LIMIT_WAITS = 5


@dataclass
class ExtractionResult:
    payload: LLMExtractionPayload | None
    usage_records: list[UsageRecord]
    error: str | None = None


@dataclass
class _Call:
    """Where a call belongs, for usage records and progress events."""

    domain: str
    job_id: str
    emitter: ProgressEmitter
    usage: list[UsageRecord]


class GroqExtractor:
    def __init__(self, settings: Settings):
        self.settings = settings
        # Retries are handled here, not in the SDK, so that every one is logged and visible.
        self._client: Groq | None = (
            Groq(api_key=settings.groq_api_key, timeout=settings.groq_request_timeout_seconds, max_retries=0)
            if settings.groq_configured else None
        )
        self._json_schema_unsupported = False

    async def extract(
        self,
        domain: str,
        pages: list[ExtractedPage],
        emitter: ProgressEmitter,
        job_id: str,
        search_snippets: list[dict] | None = None,
    ) -> ExtractionResult:
        if not self._client:
            return ExtractionResult(payload=None, usage_records=[], error="GROQ_API_KEY is not configured")

        call = _Call(domain, job_id, emitter, [])
        snippets = list(search_snippets or [])
        emitter.emit("calling_groq", f"Calling {self.settings.groq_model}", domain=domain)

        for _ in range(_MAX_REDUCTIONS + 1):
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(domain, pages, snippets)},
            ]
            text, error = await self._complete(messages, call, "extraction", self.settings.groq_model)
            if error != "payload_too_large":
                break
            reduced = reduce_payload(pages, snippets)
            if reduced is None:
                break
            pages, snippets = reduced
            emitter.emit(
                "retrying", f"Request too large, retrying with less text ({len(pages)} pages, {len(snippets)} search results)",
                domain=domain,
            )
        if error:
            return ExtractionResult(payload=None, usage_records=call.usage, error=error)

        payload, problem = parse_and_validate(text)
        if payload is None:
            emitter.emit("retrying", f"Output failed validation, asking for one correction: {problem}", domain=domain)
            messages += [
                {"role": "assistant", "content": text or "{}"},
                {"role": "user", "content": build_correction_prompt(problem or "invalid JSON")},
            ]
            model = self.settings.groq_correction_model or self.settings.groq_model
            text, error = await self._complete(messages, call, "correction", model)
            if error:
                return ExtractionResult(payload=None, usage_records=call.usage, error=f"correction failed: {error}")
            payload, problem = parse_and_validate(text)
        if payload is None:
            return ExtractionResult(
                payload=None, usage_records=call.usage, error=f"output still invalid after correction: {problem}",
            )
        emitter.emit("validating_output", "Structured output passed schema validation", domain=domain)
        return ExtractionResult(payload=payload, usage_records=call.usage)

    async def _complete(
        self, messages: list[dict], call: _Call, call_type: str, model: str,
    ) -> tuple[str | None, str | None]:
        """One logical completion, including retries. Returns (text, error)."""
        attempts = self.settings.max_retries + 1
        error = "no attempt was made"
        attempt = 0
        rate_limit_waits = 0
        while attempt < attempts:
            attempt += 1
            start = time.monotonic()
            try:
                response = await asyncio.to_thread(self._request, model, messages)
            except (APIStatusError, APIConnectionError) as exc:
                status = getattr(exc, "status_code", None)
                message = str(exc).lower()
                if status == 400 and "response_format" in message and not self._json_schema_unsupported:
                    log_extra(logger, 30, "model rejected json_schema, using json_object", model=model)
                    self._json_schema_unsupported = True
                    attempt -= 1  # a capability probe, not a failed attempt
                    continue

                error, wait = self._diagnose(exc, status, message, attempt)
                self._record(call, call_type, model, start, error=error)
                log_extra(logger, 30, "groq call failed", domain=call.domain, attempt=attempt, error=error)
                fallback = self.settings.groq_fallback_model
                if wait is None and status == 429 and fallback and model != fallback:
                    # Groq counts quota per model, so another model can usually finish the job.
                    call.emitter.emit(
                        "retrying", f"{model} is out of quota, switching to {fallback}", domain=call.domain,
                    )
                    model = fallback
                    attempt -= 1
                    continue
                if wait is not None and status == 429 and rate_limit_waits < _MAX_RATE_LIMIT_WAITS:
                    # Being asked to wait is not a failure, so it does not use up an attempt.
                    rate_limit_waits += 1
                    attempt -= 1
                elif wait is None or attempt >= attempts:
                    return None, error
                call.emitter.emit(
                    "retrying", f"Groq: {error}. Waiting {wait:.0f}s before trying again", domain=call.domain,
                )
                await asyncio.sleep(wait)
                continue

            self._record(call, call_type, model, start, usage=response.usage)
            return response.choices[0].message.content or "", None
        return None, error

    def _diagnose(self, exc: Exception, status: int | None, message: str, attempt: int) -> tuple[str, float | None]:
        """Short reason plus seconds to wait before retrying; None means do not retry.

        Raw API messages are not passed on: they include the account's organisation id.
        """
        backoff = self.settings.retry_backoff_base_seconds * 2 ** (attempt - 1)
        if status == 413 or "request too large" in message:
            return "payload_too_large", None
        if status == 429:
            headers = getattr(getattr(exc, "response", None), "headers", {})
            try:
                wait = max(float(headers.get("retry-after", backoff)) + 1, backoff)
            except ValueError:
                wait = backoff
            if wait > _MAX_RATE_LIMIT_WAIT_SECONDS:
                return f"quota used up, resets in {round(wait / 60)} min (HTTP 429)", None
            return "rate limited (HTTP 429)", wait
        if status == 400 and "json_validate_failed" in message:
            return "model did not produce schema-valid JSON", backoff
        if status is None:
            return "could not reach Groq", backoff
        if status >= 500:
            return f"Groq server error (HTTP {status})", backoff
        return f"Groq rejected the request (HTTP {status})", None

    def _record(self, call: _Call, call_type: str, model: str, start: float, usage=None, error: str | None = None) -> None:
        tokens_in = usage.prompt_tokens if usage else 0
        tokens_out = usage.completion_tokens if usage else 0
        call.usage.append(UsageRecord(
            id=str(uuid.uuid4()), job_id=call.job_id, domain=call.domain, model=model, call_type=call_type,
            input_tokens=tokens_in, output_tokens=tokens_out, total_tokens=tokens_in + tokens_out,
            estimated_cost_usd=estimate_cost_usd(model, tokens_in, tokens_out),
            success=error is None, error=error, latency_ms=int((time.monotonic() - start) * 1000),
        ))

    def _request(self, model: str, messages: list[dict]):
        assert self._client is not None  # extract() returns early without a client
        extra = {"reasoning_effort": self.settings.groq_reasoning_effort} if "gpt-oss" in model else None
        if self._json_schema_unsupported:
            schema_text = json.dumps(extraction_json_schema()["schema"])
            messages = [*messages, {"role": "system", "content": f"Reply with JSON matching this schema: {schema_text}"}]
            response_format: dict = {"type": "json_object"}
        else:
            response_format = {"type": "json_schema", "json_schema": extraction_json_schema()}
        return self._client.chat.completions.create(
            model=model, messages=messages, max_tokens=self.settings.groq_max_output_tokens, temperature=0.1,
            response_format=response_format, extra_body=extra,
        )


def reduce_payload(
    pages: list[ExtractedPage], snippets: list[dict],
) -> tuple[list[ExtractedPage], list[dict]] | None:
    """Next smaller prompt after a 413, or None if nothing more can go.

    Least valuable content goes first: trailing search results, then Pricing/Product pages,
    and About/Team/Contact last.
    """
    if len(snippets) > 3:
        return pages, snippets[: max(3, len(snippets) * 2 // 3)]
    if len(pages) > 1:
        lowest = min(pages, key=lambda page: page_type_priority(page.page_type))
        return [page for page in pages if page is not lowest], snippets
    if pages and len(pages[0].text) > _MIN_SINGLE_PAGE_CHARS:
        half = max(_MIN_SINGLE_PAGE_CHARS, len(pages[0].text) // 2)
        return [dataclasses.replace(pages[0], text=pages[0].text[:half])], snippets
    return None


def parse_and_validate(text: str | None) -> tuple[LLMExtractionPayload | None, str | None]:
    if not text or not text.strip():
        return None, "empty response"
    # The model likes typographic hyphens and spaces, which break searching and copying.
    text = text.replace("\u2011", "-").replace("\u202f", " ").replace("\u00a0", " ")
    try:
        return LLMExtractionPayload.model_validate(json.loads(text)), None
    except json.JSONDecodeError as exc:
        return None, f"not valid JSON: {exc}"
    except ValidationError as exc:
        return None, "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:5])
