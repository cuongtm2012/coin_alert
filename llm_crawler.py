import argparse
import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from crawl4ai import AsyncWebCrawler, BrowserConfig, CacheMode, CrawlerRunConfig, LLMConfig
from crawl4ai import LLMExtractionStrategy


SOURCES = [
    "https://www.federalreserve.gov/",
    "https://changehero.io/",
    "https://www.altrady.com/",
    "https://www.investing.com/",
    "https://bloomingbit.io/",
    "https://cryptobriefing.com/",
    "https://www.bitget.com/",
    "https://www.kucoin.com/",
    "https://tokenomist.ai/",
    "https://www.mexc.com/",
    "https://crypto-corner.com/",
    "https://www.theblock.co/",
    "https://www.coinglass.com/vi",
]


def _get_llm_strategy():
    token = os.getenv("OPENAI_API_KEY")
    provider = os.getenv("CRAWLER_LLM_PROVIDER", "openai/gpt-4o-mini")
    if not token:
        return None

    instruction = (
        "You are extracting market-intelligence snippets for a crypto morning bulletin. "
        "Return a compact JSON array, each item includes: "
        "source_type(macro|exchange|derivatives|onchain|news|other), "
        "headline, key_signal, market_impact(bullish|bearish|neutral), confidence(0-100). "
        "Use only evidence from this page and keep it concise."
    )

    return LLMExtractionStrategy(
        llm_config=LLMConfig(provider=provider, api_token=token),
        extraction_type="block",
        instruction=instruction,
    )


async def crawl_sources(urls):
    llm_strategy = _get_llm_strategy()
    browser_config = BrowserConfig(headless=True, verbose=False)
    run_config = CrawlerRunConfig(
        cache_mode=CacheMode.BYPASS,
        word_count_threshold=1,
        extraction_strategy=llm_strategy,
    )

    results = []
    async with AsyncWebCrawler(config=browser_config) as crawler:
        for url in urls:
            row = {
                "url": url,
                "ok": False,
                "title": None,
                "summary": None,
                "error": None,
                "fetched_at": datetime.now(timezone.utc).isoformat(),
            }
            try:
                result = await crawler.arun(url=url, config=run_config)
                row["ok"] = bool(result and result.success)
                row["title"] = getattr(result, "title", None)

                if llm_strategy and getattr(result, "extracted_content", None):
                    row["summary"] = result.extracted_content
                else:
                    markdown = ""
                    if getattr(result, "markdown", None):
                        markdown = getattr(result.markdown, "fit_markdown", "") or ""
                    row["summary"] = markdown[:2000]

                if not row["ok"]:
                    row["error"] = getattr(result, "error_message", "crawl_failed")
            except Exception as exc:
                row["error"] = str(exc)

            results.append(row)

    return results


def write_outputs(results, output_dir):
    output_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    json_path = output_dir / f"crawl_digest_{now}.json"
    md_path = output_dir / f"crawl_digest_{now}.md"

    with json_path.open("w", encoding="utf-8") as fp:
        json.dump(results, fp, ensure_ascii=False, indent=2)

    lines = ["# Crawl Digest", ""]
    for item in results:
        status = "OK" if item["ok"] else "FAIL"
        lines.append(f"## {status} - {item['url']}")
        if item.get("title"):
            lines.append(f"- title: {item['title']}")
        if item.get("error"):
            lines.append(f"- error: {item['error']}")
        if item.get("summary"):
            snippet = item["summary"].replace("\n", " ").strip()
            lines.append(f"- summary: {snippet[:700]}")
        lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    return json_path, md_path


def parse_args():
    parser = argparse.ArgumentParser(
        description="Crawl configured market sources using Crawl4AI + optional LLM extraction."
    )
    parser.add_argument(
        "--output-dir",
        default="crawler_output",
        help="Directory to write JSON and Markdown outputs.",
    )
    parser.add_argument(
        "--url",
        action="append",
        dest="urls",
        help="Optional extra URL. Can be used multiple times.",
    )
    return parser.parse_args()


async def main_async():
    args = parse_args()
    urls = SOURCES + (args.urls or [])
    # Deduplicate while preserving order.
    urls = list(dict.fromkeys(urls))

    results = await crawl_sources(urls)
    json_path, md_path = write_outputs(results, Path(args.output_dir))

    ok_count = sum(1 for x in results if x["ok"])
    print(f"Crawled {len(results)} sources. Success: {ok_count}.")
    print(f"JSON output: {json_path}")
    print(f"Markdown output: {md_path}")


if __name__ == "__main__":
    asyncio.run(main_async())
