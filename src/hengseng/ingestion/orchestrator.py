"""Concurrent top-level ingestion and database persistence."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

from hengseng.config import ASSET_BY_TICKER, ASSET_UNIVERSE, AssetSpec
from hengseng.db import Database

from .firecrawl_client import FirecrawlCLI
from .market_data import ingest_market_data
from .news_scraper import ingest_news
from .social_hk import ingest_social_hk
from .social_kr import ingest_social_kr


def _asset_job(client: FirecrawlCLI, asset: AssetSpec, days: int) -> dict[str, Any]:
    result: dict[str, Any] = {"asset": asset, "bars": [], "social": [], "news": [], "errors": []}
    for label, loader, key in (
        ("market", ingest_market_data, "bars"),
        ("social", ingest_social_hk if asset.exchange == "HKEX" else ingest_social_kr, "social"),
        ("news", ingest_news, "news"),
    ):
        try:
            result[key] = loader(client, asset) if label == "market" else loader(client, asset, days)
        except Exception as exc:
            result["errors"].append(f"{asset.ticker} {label}: {exc}")
    return result


def ingest_all(
    db: Database,
    tickers: list[str] | None = None,
    days: int = 10,
    max_workers: int = 2,
) -> dict[str, Any]:
    db.init_db()
    selected = [
        ASSET_BY_TICKER[ticker.upper()]
        for ticker in (tickers or [asset.ticker for asset in ASSET_UNIVERSE])
        if ticker.upper() in ASSET_BY_TICKER
    ]
    result: dict[str, Any] = {
        "tickers_processed": [asset.ticker for asset in selected],
        "price_bars": 0,
        "social_posts": 0,
        "news_articles": 0,
        "errors": [],
    }
    client = FirecrawlCLI()
    workers = max(1, min(max_workers, len(selected) or 1))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = [executor.submit(_asset_job, client, asset, days) for asset in selected]
        for future in as_completed(futures):
            try:
                item = future.result()
                result["price_bars"] += db.upsert_price_bars(item["bars"])
                result["social_posts"] += db.upsert_social_posts(item["social"])
                result["news_articles"] += db.upsert_news_articles(item["news"])
                result["errors"].extend(item["errors"])
            except Exception as exc:
                result["errors"].append(str(exc))
    return result
