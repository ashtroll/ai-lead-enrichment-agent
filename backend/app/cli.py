"""ScoutAI CLI - the mandatory, frontend-independent deliverable.

Usage:
    python -m app.cli run postman.com supabase.com vapi.ai
    python -m app.cli run --domains-file domains.txt --output output/output.json
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import typer

from app.core.config import OUTPUT_DIR, get_settings
from app.core.events import ProgressEvent
from app.core.logging import configure_logging
from app.db.database import SessionLocal, init_db
from app.extraction.pricing import format_usage
from app.services.job_service import create_job, fail_job, run_job

app = typer.Typer(add_completion=False, help="ScoutAI - Autonomous Lead Enrichment Agent CLI")


def _print_event(event: ProgressEvent) -> None:
    domain_tag = f"[{event.domain}] " if event.domain else ""
    typer.echo(f"  {domain_tag}{event.stage}: {event.message}")


@app.command()
def run(
    domains: list[str] = typer.Argument(None, help="One or more company domains, e.g. postman.com supabase.com"),
    domains_file: Path | None = typer.Option(None, "--domains-file", help="Text file, one domain per line"),
    output: Path = typer.Option(OUTPUT_DIR / "output.json", "--output", "-o", help="Where to write the combined output JSON"),
):
    """Run the autonomous enrichment agent against one or more domains."""
    # Windows consoles default to cp1252, which cannot print names or punctuation found on real sites.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    configure_logging()
    settings = get_settings()

    all_domains = list(domains or [])
    if domains_file:
        all_domains += [line.strip() for line in domains_file.read_text().splitlines() if line.strip()]

    if not all_domains:
        typer.secho("No domains provided. Pass them as arguments or via --domains-file.", fg=typer.colors.RED)
        raise typer.Exit(code=1)

    if not settings.groq_configured:
        typer.secho(
            "WARNING: GROQ_API_KEY is not set. Crawling will proceed but every domain will "
            "fail at the extraction step. Set it in your .env file.",
            fg=typer.colors.YELLOW,
        )

    typer.secho(f"ScoutAI - researching {len(all_domains)} domain(s): {', '.join(all_domains)}", fg=typer.colors.CYAN, bold=True)

    usage: dict[str, dict] = {}

    def show(event: ProgressEvent) -> None:
        _print_event(event)
        if event.stage == "tracking_cost":
            usage[event.domain] = event.data

    init_db()
    session = SessionLocal()
    job = create_job(session, all_domains, runner="cli")
    try:
        typer.echo(f"Job created: {job.id}\n")
        profiles = asyncio.run(run_job(session, job.id, all_domains, settings=settings, cli_sink=show))
    except BaseException:  # including Ctrl+C: do not leave the job marked as running
        fail_job(session, job.id)
        raise
    finally:
        session.close()

    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps([p.model_dump(mode="json") for p in profiles], indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    typer.echo()
    succeeded = sum(1 for p in profiles if p.processing_status in ("success", "partial"))
    typer.secho(f"Done. {succeeded}/{len(profiles)} domain(s) produced usable data.", fg=typer.colors.GREEN, bold=True)
    typer.secho(f"Output written to {output.resolve()}", fg=typer.colors.GREEN)

    for p in profiles:
        status = p.processing_status
        color = {"success": typer.colors.GREEN, "partial": typer.colors.YELLOW}.get(status, typer.colors.RED)
        typer.secho(f"  - {p.domain}: {status}" + (f" ({p.error_reason})" if p.error_reason else ""), fg=color)
        if p.domain in usage:
            typer.echo(f"      {format_usage(**_usage_args(usage[p.domain]))}")

    costs = [item["estimated_cost_usd"] for item in usage.values()]
    total = format_usage(
        sum(item["input_tokens"] for item in usage.values()), sum(item["output_tokens"] for item in usage.values()),
        None if None in costs else sum(costs),
    )
    typer.secho(f"Total Groq usage: {total}", bold=True)


def _usage_args(data: dict) -> dict:
    return {
        "input_tokens": data["input_tokens"], "output_tokens": data["output_tokens"],
        "cost_usd": data["estimated_cost_usd"],
    }


# A second command also stops Typer from collapsing the app and reading "run" as a domain.
@app.command()
def version() -> None:
    """Print the ScoutAI version."""
    typer.echo("ScoutAI CLI 1.0.0")


if __name__ == "__main__":
    app()
