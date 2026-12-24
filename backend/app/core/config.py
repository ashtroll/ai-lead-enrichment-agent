"""Central application configuration, loaded from environment variables."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent
OUTPUT_DIR = REPO_ROOT / "output"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- LLM provider (Groq is the only runtime dependency; mandatory) ---
    groq_api_key: str | None = Field(default=None, alias="GROQ_API_KEY")
    groq_model: str = Field(default="openai/gpt-oss-120b", alias="GROQ_MODEL")
    groq_correction_model: str | None = Field(default=None, alias="GROQ_CORRECTION_MODEL")
    groq_fallback_model: str | None = Field(default="openai/gpt-oss-20b", alias="GROQ_FALLBACK_MODEL")
    groq_max_output_tokens: int = Field(default=1700, alias="GROQ_MAX_OUTPUT_TOKENS")
    groq_reasoning_effort: str = Field(default="low", alias="GROQ_REASONING_EFFORT")
    groq_request_timeout_seconds: float = Field(default=60.0, alias="GROQ_TIMEOUT_SECONDS")

    # --- Optional bonus: Tavily external search ---
    tavily_api_key: str | None = Field(default=None, alias="TAVILY_API_KEY")

    # --- Crawler limits (kept conservative on purpose, see docs/architecture.md) ---
    max_pages_per_domain: int = Field(default=8, alias="MAX_PAGES_PER_DOMAIN")
    max_concurrent_pages: int = Field(default=3, alias="MAX_CONCURRENT_PAGES")
    page_navigation_timeout_ms: int = Field(default=20000, alias="PAGE_NAV_TIMEOUT_MS")
    max_content_chars_per_page: int = Field(default=4000, alias="MAX_CONTENT_CHARS_PER_PAGE")
    max_total_content_chars: int = Field(default=14000, alias="MAX_TOTAL_CONTENT_CHARS")
    max_search_content_chars: int = Field(default=6000, alias="MAX_SEARCH_CONTENT_CHARS")
    max_retries: int = Field(default=2, alias="MAX_RETRIES")
    retry_backoff_base_seconds: float = Field(default=1.5, alias="RETRY_BACKOFF_BASE_SECONDS")
    respect_robots_txt: bool = Field(default=True, alias="RESPECT_ROBOTS_TXT")
    user_agent: str = Field(
        default="ScoutAI-ResearchBot/1.0",
        alias="SCOUT_USER_AGENT",
    )

    # --- Agent loop bonus ---
    enable_agentic_search: bool = Field(default=True, alias="ENABLE_AGENTIC_SEARCH")
    max_search_queries_per_domain: int = Field(default=6, alias="MAX_SEARCH_QUERIES_PER_DOMAIN")

    # --- Persistence ---
    database_url: str = Field(default=f"sqlite:///{BACKEND_DIR}/scoutai.db", alias="DATABASE_URL")

    # --- API server ---
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"])

    @property
    def groq_configured(self) -> bool:
        return bool(self.groq_api_key)

    @property
    def tavily_configured(self) -> bool:
        return bool(self.tavily_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def ensure_output_dir() -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return OUTPUT_DIR
