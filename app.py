"""FastAPI backend for browsing daily briefs and running BYOK topic scrapes."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from daily_scraper import (
    DEFAULT_MODEL,
    generate_topic_brief,
    load_environment,
    parse_topics,
)

BASE_DIR = Path(__file__).resolve().parent
REPORTS_DIR = BASE_DIR / "reports"
STATIC_DIR = BASE_DIR / "static"
TOPICS_FILE = BASE_DIR / "topics.txt"

load_environment(BASE_DIR)

app = FastAPI(title="AI Knowledge Scraper", version="0.1.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class GenerateRequest(BaseModel):
    """Payload for an on-demand topic scrape (BYOK by default)."""

    topic: str = Field(..., min_length=2, max_length=160)
    tavily_api_key: str | None = Field(default=None, max_length=256)
    gemini_api_key: str | None = Field(default=None, max_length=256)
    time_range: Literal["day", "week", "month", "year"] = "day"
    max_results: int = Field(default=5, ge=1, le=10)


def _allow_server_keys() -> bool:
    flag = os.getenv("ALLOW_SERVER_KEYS_IN_API", "").strip().lower()
    return flag in {"1", "true", "yes"} and bool(
        os.getenv("TAVILY_API_KEY") and os.getenv("GEMINI_API_KEY")
    )


def _parse_report_file(path: Path) -> dict[str, str]:
    """Extract metadata and Markdown body from a saved report file."""
    content = path.read_text(encoding="utf-8")
    stem = path.stem
    match = re.match(r"^(\d{4}-\d{2}-\d{2})_(.+)$", stem)
    report_date = match.group(1) if match else ""
    topic_slug = match.group(2).replace("_", " ") if match else stem

    title = topic_slug
    for line in content.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
            break

    topic_match = re.match(r"^Daily Brief:\s*(.+?)\s*\(\d{4}-\d{2}-\d{2}\)$", title)
    topic_label = topic_match.group(1) if topic_match else topic_slug

    return {
        "id": path.name,
        "filename": path.name,
        "date": report_date,
        "topic": topic_label,
        "title": title,
        "markdown": content,
    }


@app.get("/")
async def index() -> FileResponse:
    """Serve the single-page web UI."""
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


@app.get("/api/config")
async def get_config() -> dict[str, object]:
    """Return non-sensitive UI configuration."""
    return {
        "topics": parse_topics(None, TOPICS_FILE),
        "allow_server_keys": _allow_server_keys(),
        "default_model": DEFAULT_MODEL,
    }


@app.get("/api/briefs")
async def list_briefs() -> dict[str, list[dict[str, str]]]:
    """List saved daily Markdown briefs, newest first."""
    if not REPORTS_DIR.exists():
        return {"briefs": []}

    files = sorted(REPORTS_DIR.glob("*.md"), key=lambda p: p.name, reverse=True)
    briefs = [_parse_report_file(path) for path in files]
    return {"briefs": briefs}


@app.post("/api/generate")
async def generate_brief(payload: GenerateRequest) -> dict[str, object]:
    """Run an on-demand scrape and brief synthesis using BYOK (or local opt-in keys)."""
    topic = payload.topic.strip()
    if len(topic) < 2:
        raise HTTPException(status_code=400, detail="Topic must be at least 2 characters.")

    tavily_key = (payload.tavily_api_key or "").strip()
    gemini_key = (payload.gemini_api_key or "").strip()

    if not (tavily_key and gemini_key):
        if _allow_server_keys():
            tavily_key = tavily_key or (os.getenv("TAVILY_API_KEY") or "")
            gemini_key = gemini_key or (os.getenv("GEMINI_API_KEY") or "")
        else:
            raise HTTPException(
                status_code=400,
                detail="Please enter both your Tavily API key and Gemini API key.",
            )

    try:
        result = await run_in_threadpool(
            generate_topic_brief,
            topic,
            tavily_key,
            gemini_key,
            time_range=payload.time_range,
            max_results=payload.max_results,
            model=DEFAULT_MODEL,
            conn=None,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Scrape or synthesis failed ({type(exc).__name__}). Check your API keys and try again.",
        ) from exc

    return {
        "topic": result["topic"],
        "date": result["date"],
        "articles_count": result["articles_count"],
        "sources": result["sources"],
        "markdown": result["markdown"],
    }
