from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes_companies import router as companies_router
from app.api.routes_export import router as export_router
from app.api.routes_jobs import router as jobs_router
from app.api.routes_usage import router as usage_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.database import SessionLocal, init_db
from app.services.job_service import fail_interrupted_jobs

configure_logging()
settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    with SessionLocal() as session:
        fail_interrupted_jobs(session)
    yield


app = FastAPI(title="ScoutAI API", description="Backend for the ScoutAI dashboard", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(jobs_router)
app.include_router(companies_router)
app.include_router(usage_router)
app.include_router(export_router)


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "model": settings.groq_model,
        "groq_configured": settings.groq_configured,
        "tavily_configured": settings.tavily_configured,
    }
