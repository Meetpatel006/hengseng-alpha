"""Recent asset news ingestion through Firecrawl news search."""

from __future__ import annotations

import hashlib
from typing import Any
from urllib.parse import urlparse

from hengseng.config import AssetSpec
from hengseng.schemas import NewsArticle

from .firecrawl_client import FirecrawlCLI
from .social_hk import _items
from .timestamps import parse_to_utc, within_lookback


def parse_news_results(
    payload: Any,
    asset: AssetSpec,
    days: int = 10,
    now_utc: Any = None,
) -> list[NewsArticle]:
    output: list[NewsArticle] = []
    for item in _items(payload):
        url = str(item.get("url") or item.get("link") or "").strip()
        if not url:
            continue
        raw_time = (
            item.get("published_date")
            or item.get("publishedDate")
            or item.get("published")
            or item.get("date")
            or item.get("timestamp")
            or ""
        )
        published = parse_to_utc(raw_time, "UTC", now_utc)
        if raw_time and not within_lookback(published, days, now_utc):
            continue
        title = str(item.get("title") or item.get("name") or "").strip()
        snippet = str(item.get("description") or item.get("snippet") or "").strip()
        if not title:
            continue
        output.append(
            NewsArticle(
                article_id=hashlib.sha1(url.encode("utf-8")).hexdigest(),
                ticker=asset.ticker,
                exchange=asset.exchange,
                source_domain=urlparse(url).netloc,
                published_utc=published,
                title=title,
                snippet=snippet,
                full_text=str(item.get("markdown") or ""),
                url=url,
            )
        )
    return output


def ingest_news(client: FirecrawlCLI, asset: AssetSpec, days: int = 10) -> list[NewsArticle]:
    query = f"{asset.name_en} {asset.ticker} stock"
    for tbs in ("qdr:w", "qdr:m"):
        try:
            articles = parse_news_results(
                client.search(query, sources="news", tbs=tbs, limit=8),
                asset,
                days,
            )
            if articles:
                return articles
        except Exception:
            continue
    return []


ingest_news_articles = ingest_news
