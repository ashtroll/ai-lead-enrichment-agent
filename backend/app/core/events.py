"""Progress event plumbing shared by the crawler, extraction and agent layers.

A single `ProgressEmitter` is created per job and threaded through every
stage. The CLI prints events as plain log lines; the FastAPI layer forwards
the exact same events over SSE. Nothing here is simulated - every event
corresponds to a real action the pipeline just took.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass
class ProgressEvent:
    job_id: str
    domain: str | None
    stage: str
    message: str
    data: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)


class ProgressEmitter:
    def __init__(self, job_id: str, sink: Callable[[ProgressEvent], None] | None = None):
        self.job_id = job_id
        self._sink = sink

    def emit(self, stage: str, message: str, domain: str | None = None, **data: Any) -> ProgressEvent:
        event = ProgressEvent(job_id=self.job_id, domain=domain, stage=stage, message=message, data=data)
        if self._sink:
            self._sink(event)
        return event
