"""Expected failure modes that callers handle by type."""
from __future__ import annotations


class ScoutAIError(Exception):
    """Base class for all expected failure modes."""


class DomainValidationError(ScoutAIError):
    """User input is not a usable domain name."""


class CrawlBlockedError(ScoutAIError):
    """Bot detection, WAF or access denied. Never retried and never bypassed."""
