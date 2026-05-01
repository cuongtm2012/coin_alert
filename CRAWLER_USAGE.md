# LLM Crawler Usage

Script: `llm_crawler.py`

## 1) Install dependency

```bash
pip install -r requirements-crawler.txt
crawl4ai-setup
```

If Playwright browser is missing:

```bash
python -m playwright install chromium
```

## 2) Configure LLM key (optional but recommended)

If `OPENAI_API_KEY` is set, crawler will use LLM extraction.
If not set, crawler still works and returns cleaned markdown snippets.

PowerShell:

```powershell
$env:OPENAI_API_KEY="your_key_here"
```

Optional provider override:

```powershell
$env:CRAWLER_LLM_PROVIDER="openai/gpt-4o-mini"
```

## 3) Run crawl

```bash
python llm_crawler.py
```

Output files are written to `crawler_output/`:

- `crawl_digest_<timestamp>.json`
- `crawl_digest_<timestamp>.md`

## 4) Add extra URL ad-hoc

```bash
python llm_crawler.py --url https://example.com/news
```
