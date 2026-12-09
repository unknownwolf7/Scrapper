# AI Knowledge Scraper

Automated research scraper that finds recent news on your topics using **Tavily**, extracts full article text with **Trafilatura**, deduplicates URLs in **SQLite** (`history.db`), and synthesizes sourced Markdown briefings with **Gemini**.

Includes both a **daily CLI runner** (`daily_scraper.py`) and a **FastAPI + web dashboard** (`app.py` + `static/`) supporting **BYOK (Bring Your Own Key)** for safe public deployment.

## Project Structure

- `daily_scraper.py` — Standalone scraper & brief generator (CLI + reusable module)
- `app.py` — FastAPI backend (`GET /api/briefs`, `GET /api/config`, `POST /api/generate`)
- `static/` — Web UI for reading daily briefs and running custom BYOK topic scrapes
- `topics.txt` — Daily tracked topics (one per line)
- `reports/` — Generated daily Markdown briefs (`YYYY-MM-DD_<topic>.md`)
- `history.db` — SQLite database tracking already-seen URLs for daily runs
- `prototy.ipynb` — Original Jupyter notebook prototype

## Local Setup

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Keep your keys in `proto.env` or `.env` (never commit this file):
   ```env
   TAVILY_API_KEY=...
   GEMINI_API_KEY=...
   ```
3. Run the daily scraper CLI:
   ```bash
   python daily_scraper.py
   python daily_scraper.py --topic "quantum computing"
   python daily_scraper.py --dry-run
   ```
4. Start the web dashboard:
   ```bash
   uvicorn app:app --reload
   ```
   Then open `http://127.0.0.1:8000` in your browser.

## Public Deployment & API Key Safety (BYOK)

- By default, `POST /api/generate` requires visitors to supply their own **Tavily** and **Gemini** API keys in the browser (`sessionStorage` only; never saved on the server or in Git).
- For personal local convenience only, you may set `ALLOW_SERVER_KEYS_IN_API=true` in your local `.env` / `proto.env`. Keep it `false` when deploying publicly.
- When you are ready to automate daily runs on GitHub, add a `.github/workflows/daily-brief.yml` workflow with `TAVILY_API_KEY` and `GEMINI_API_KEY` stored in **GitHub Repository Secrets**.
