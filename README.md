# Daily AI Knowledge Scraper

Automated daily research scraper that finds recent news on your configured topics using **Tavily**, extracts full article text with **Trafilatura**, deduplicates URLs in **SQLite** (`history.db`), and synthesizes sourced Markdown briefings with **Gemini** into `reports/`.

## Project Files

- `daily_scraper.py` — Standalone CLI script for daily automated runs
- `topics.txt` — List of topics to track daily (one per line)
- `reports/` — Generated daily Markdown briefs (`YYYY-MM-DD_<topic>.md`)
- `history.db` — SQLite database tracking already-seen URLs across runs
- `prototy.ipynb` — Original Jupyter notebook prototype
- `.github/workflows/daily-brief.yml` — GitHub Actions workflow running daily at 09:00 IST (03:30 UTC)

## Local Usage

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Ensure `proto.env` (or `.env`) contains your keys (never commit this file):
   ```env
   TAVILY_API_KEY=...
   GEMINI_API_KEY=...
   ```
3. Edit `topics.txt` with the topics you want tracked daily, or pass `--topic` directly:
   ```bash
   python daily_scraper.py
   python daily_scraper.py --topic "quantum computing"
   python daily_scraper.py --dry-run
   ```

## Automated Daily Runs on GitHub

1. Create a new repository on GitHub and push this local repo:
   ```bash
   git remote add origin https://github.com/<your-username>/<your-repo>.git
   git push -u origin main
   ```
2. In your GitHub repository, go to **Settings → Secrets and variables → Actions** and add two **Repository secrets**:
   - `TAVILY_API_KEY`
   - `GEMINI_API_KEY`
3. Under **Actions → Daily AI Knowledge Brief**, you can click **Run workflow** anytime (optionally typing a one-off topic), and it will automatically run every day at **09:00 IST (03:30 UTC)** and commit new briefs to `reports/`.
