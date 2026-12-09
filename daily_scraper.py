"""Daily AI knowledge scraper and briefing generator.

Searches for recent news on configured topics via Tavily, extracts full article
text with Trafilatura, deduplicates against SQLite history, synthesizes a
sourced Markdown briefing with Gemini, and logs seen URLs.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import sqlite3
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import trafilatura
from dotenv import load_dotenv
from google import genai
from tavily import TavilyClient

DEFAULT_TOPICS = ["open-source AI agents"]
DEFAULT_MODEL = "gemini-3.5-flash-lite"


def load_environment(base_dir: Path) -> None:
    """Load env vars from proto.env / .env if present without overriding CI secrets."""
    for env_name in ("proto.env", ".env"):
        env_path = base_dir / env_name
        if env_path.exists():
            load_dotenv(env_path, override=False)


def parse_topics(
    cli_topics: list[str] | None,
    topics_file: Path,
) -> list[str]:
    """Resolve topics from CLI flags, SCRAPER_TOPICS env var, or topics.txt."""
    if cli_topics:
        return [t.strip() for t in cli_topics if t.strip()]

    env_topics = os.getenv("SCRAPER_TOPICS", "").strip()
    if env_topics:
        return [t.strip() for t in env_topics.split(",") if t.strip()]

    if topics_file.exists():
        lines = topics_file.read_text(encoding="utf-8").splitlines()
        parsed = [
            line.strip()
            for line in lines
            if line.strip() and not line.strip().startswith("#")
        ]
        if parsed:
            return parsed

    return list(DEFAULT_TOPICS)


def hash_url(url: str) -> str:
    """Return canonical SHA-256 hash for URL deduplication."""
    normalized = url.strip().rstrip("/").lower().encode("utf-8")
    return hashlib.sha256(normalized).hexdigest()


def init_db(db_path: Path) -> sqlite3.Connection:
    """Open SQLite history database and ensure seen_urls schema exists."""
    conn = sqlite3.connect(db_path, timeout=10.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS seen_urls (
            url_hash TEXT PRIMARY KEY,
            url TEXT NOT NULL,
            title TEXT,
            topic TEXT,
            seen_at TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_seen_topic ON seen_urls(topic);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_seen_at ON seen_urls(seen_at);")
    conn.commit()
    return conn


def close_db_cleanly(conn: sqlite3.Connection) -> None:
    """Checkpoint WAL and switch to DELETE mode so history.db is a single file."""
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    conn.execute("PRAGMA journal_mode=DELETE;")
    conn.commit()
    conn.close()


def is_seen(conn: sqlite3.Connection, url: str) -> bool:
    """Check whether a URL has already been recorded in seen_urls."""
    row = conn.execute(
        "SELECT 1 FROM seen_urls WHERE url_hash = ? LIMIT 1",
        (hash_url(url),),
    ).fetchone()
    return row is not None


def fetch_new_articles(
    tavily: TavilyClient,
    conn: sqlite3.Connection | None,
    topic: str,
    time_range: str,
    max_results: int,
) -> list[dict[str, Any]]:
    """Query Tavily for a topic and extract unseen article contents."""
    res = tavily.search(
        query=topic,
        topic="news",
        time_range=time_range,
        max_results=max_results,
    )

    rows: list[dict[str, Any]] = []
    batch_hashes: set[str] = set()

    for item in res.get("results", []):
        url = item.get("url", "").strip()
        if not url:
            continue

        url_digest = hash_url(url)
        if url_digest in batch_hashes or (conn is not None and is_seen(conn, url)):
            continue
        batch_hashes.add(url_digest)

        extracted: str | None = None
        try:
            html = trafilatura.fetch_url(url)
            if html:
                extracted = trafilatura.extract(html, output_format="markdown")
        except Exception as exc:
            print(f"  [warn] trafilatura failed for {url}: {exc}", file=sys.stderr)

        used_full = bool(extracted and len(extracted) > 200)
        text = extracted if used_full else (item.get("content") or "")

        rows.append(
            {
                "published": item.get("published_date") or "Unknown",
                "method": "trafilatura" if used_full else "tavily_snippet",
                "chars": len(text),
                "title": item.get("title") or "Untitled",
                "url": url,
                "content": text[:6000],
            }
        )

    return rows


def synthesize_brief(
    client: genai.Client,
    model: str,
    topic: str,
    rows: list[dict[str, Any]],
) -> str:
    """Generate a Markdown daily brief from scraped articles using Gemini."""
    sources_text = "\n\n---\n\n".join(
        f"### [{i}] {r['title']}\nURL: {r['url']}\nPublished: {r['published']}\n\n{r['content']}"
        for i, r in enumerate(rows, start=1)
    )

    prompt = f"""
You are a technical research analyst writing a daily briefing on: "{topic}".
Use ONLY the provided sources and attach an inline Markdown link [Title](URL) to every factual claim.

Format:
# Daily Brief: {topic} ({date.today().isoformat()})

## Top Updates
- 3 to 5 concise bullets covering concrete developments.

## Emerging Insights
- 2 to 3 analytical takeaways explaining why these updates matter. Separate inference from reported facts.

## Sources
- Bullet list of cited articles with dates.

SOURCES:
{sources_text}
""".strip()

    response = client.models.generate_content(
        model=model,
        contents=prompt,
    )
    if not response.text:
        raise RuntimeError(f"Gemini returned an empty response for topic '{topic}'.")
    return response.text.strip()


def generate_topic_brief(
    topic: str,
    tavily_api_key: str,
    gemini_api_key: str,
    *,
    time_range: str = "day",
    max_results: int = 5,
    model: str = DEFAULT_MODEL,
    conn: sqlite3.Connection | None = None,
) -> dict[str, Any]:
    """Run search, extraction, and Gemini synthesis for a single topic."""
    tavily = TavilyClient(api_key=tavily_api_key)
    rows = fetch_new_articles(
        tavily=tavily,
        conn=conn,
        topic=topic,
        time_range=time_range,
        max_results=max_results,
    )
    sources = [
        {
            "title": r["title"],
            "url": r["url"],
            "published": r["published"],
            "method": r["method"],
            "chars": r["chars"],
        }
        for r in rows
    ]
    if not rows:
        return {
            "topic": topic,
            "date": date.today().isoformat(),
            "articles_count": 0,
            "sources": [],
            "markdown": None,
            "rows": [],
        }

    gemini_client = genai.Client(api_key=gemini_api_key)
    markdown = synthesize_brief(gemini_client, model, topic, rows)
    return {
        "topic": topic,
        "date": date.today().isoformat(),
        "articles_count": len(rows),
        "sources": sources,
        "markdown": markdown,
        "rows": rows,
    }


def save_report(reports_dir: Path, topic: str, markdown_text: str) -> Path:
    """Write or append today's Markdown brief for a topic."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "_", topic.lower()).strip("_") or "topic"
    out_file = reports_dir / f"{date.today().isoformat()}_{slug}.md"

    if out_file.exists():
        existing = out_file.read_text(encoding="utf-8").rstrip()
        out_file.write_text(f"{existing}\n\n---\n\n{markdown_text}\n", encoding="utf-8")
    else:
        out_file.write_text(f"{markdown_text}\n", encoding="utf-8")

    return out_file


def record_seen(conn: sqlite3.Connection, rows: list[dict[str, Any]], topic: str) -> None:
    """Insert newly processed URLs into SQLite history."""
    now = datetime.now(timezone.utc).isoformat()
    conn.executemany(
        """
        INSERT OR IGNORE INTO seen_urls (url_hash, url, title, topic, seen_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        [(hash_url(r["url"]), r["url"], r["title"], topic, now) for r in rows],
    )
    conn.commit()


def run_scraper(args: argparse.Namespace) -> int:
    """Execute scraping, synthesis, and persistence for all configured topics."""
    base_dir = Path(__file__).resolve().parent
    load_environment(base_dir)

    tavily_key = os.getenv("TAVILY_API_KEY")
    gemini_key = os.getenv("GEMINI_API_KEY")
    if not tavily_key:
        print("Error: TAVILY_API_KEY is not set.", file=sys.stderr)
        return 1
    if not args.dry_run and not gemini_key:
        print("Error: GEMINI_API_KEY is not set.", file=sys.stderr)
        return 1

    topics = parse_topics(args.topic, base_dir / args.topics_file)
    db_path = base_dir / args.db
    reports_dir = base_dir / args.reports_dir

    tavily = TavilyClient(api_key=tavily_key)
    gemini_client = None if args.dry_run else genai.Client(api_key=gemini_key)

    conn = init_db(db_path)
    failures = 0
    try:
        for topic in topics:
            print(f"\n=== Topic: {topic} ===")
            try:
                rows = fetch_new_articles(
                    tavily=tavily,
                    conn=conn,
                    topic=topic,
                    time_range=args.time_range,
                    max_results=args.max_results,
                )
                print(f"Net-new articles found: {len(rows)}")
                for r in rows:
                    print(f"  - [{r['method']}] {r['title']} ({r['chars']} chars)")

                if not rows:
                    print("No new articles to synthesize; skipping report.")
                    continue

                if args.dry_run:
                    print("Dry run enabled: skipping Gemini synthesis, report write, and DB insert.")
                    continue

                assert gemini_client is not None
                brief = synthesize_brief(gemini_client, args.model, topic, rows)
                out_file = save_report(reports_dir, topic, brief)
                record_seen(conn, rows, topic)
                print(f"Saved report -> {out_file.relative_to(base_dir)}")
                print(f"Logged {len(rows)} URLs into {db_path.name}")
            except Exception as exc:
                failures += 1
                print(f"[error] Failed processing topic '{topic}': {exc}", file=sys.stderr)
    finally:
        close_db_cleanly(conn)

    return 1 if failures else 0


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser."""
    parser = argparse.ArgumentParser(description="Daily AI topic scraper and brief generator.")
    parser.add_argument(
        "--topic",
        action="append",
        help="Topic to scrape (repeatable). Overrides SCRAPER_TOPICS and topics.txt.",
    )
    parser.add_argument(
        "--topics-file",
        default="topics.txt",
        help="Path to newline-separated topics file (default: topics.txt).",
    )
    parser.add_argument(
        "--time-range",
        default="day",
        choices=["day", "week", "month", "year"],
        help="Tavily search recency window (default: day).",
    )
    parser.add_argument(
        "--max-results",
        type=int,
        default=5,
        help="Max Tavily search results per topic (default: 5).",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"Gemini model name (default: {DEFAULT_MODEL}).",
    )
    parser.add_argument(
        "--db",
        default="history.db",
        help="SQLite history database filename (default: history.db).",
    )
    parser.add_argument(
        "--reports-dir",
        default="reports",
        help="Directory for generated Markdown reports (default: reports).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Fetch and deduplicate articles without calling Gemini or writing files.",
    )
    return parser


if __name__ == "__main__":
    raise SystemExit(run_scraper(build_parser().parse_args()))
