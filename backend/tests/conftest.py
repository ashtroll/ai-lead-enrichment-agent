"""Shared fixtures. No test touches the internet, Groq or Tavily, and none uses the real database."""
import os
import tempfile

# Must be set before any app module creates the engine.
os.environ["DATABASE_URL"] = f"sqlite:///{tempfile.mkdtemp()}/test.db"

import pytest

from app.core.config import Settings
from app.core.events import ProgressEmitter
from app.crawler.content import ExtractedPage
from app.db.database import SessionLocal, engine
from app.db.models import Base


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None, GROQ_API_KEY="test-key", TAVILY_API_KEY=None, GROQ_MODEL="openai/gpt-oss-120b",
        PAGE_NAV_TIMEOUT_MS=1200, MAX_RETRIES=1, RETRY_BACKOFF_BASE_SECONDS=0.01,
    )


@pytest.fixture
def events() -> list:
    return []


@pytest.fixture
def emitter(events) -> ProgressEmitter:
    return ProgressEmitter("job-1", sink=events.append)


@pytest.fixture
def session():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        yield db


@pytest.fixture
def make_page():
    def make(text: str, page_type: str = "about", url: str = "https://acme.com/about", **kwargs) -> ExtractedPage:
        return ExtractedPage(url=url, title="", text=text, page_type=page_type, **kwargs)

    return make
