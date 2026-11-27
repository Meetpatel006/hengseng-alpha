"""Hong Kong retail/social ingestion via Firecrawl search and scrape."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from hengseng.config import AssetSpec
from hengseng.schemas import SocialPost

from .firecrawl_client import FirecrawlCLI
from .timestamps import parse_to_utc, within_lookback


def _items(payload: Any) -> list[dict[str, Any]]:
    """Extract search result items across Firecrawl v2 search JSON shapes."""
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        data = payload.get("data")
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        if isinstance(data, dict):
            merged: list[dict[str, Any]] = []
            for key in ("news", "web", "results", "organic", "items"):
                val = data.get(key)
                if isinstance(val, list):
                    merged.extend(x for x in val if isinstance(x, dict))
            if merged:
                return merged
        for key in ("news", "web", "results", "organic", "items"):
            val = payload.get(key)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


def _markdown(payload: Any) -> str:
    if isinstance(payload, str):
        return payload
    if isinstance(payload, dict):
        for key in ("markdown", "content", "text", "data"):
            value = payload.get(key)
            if isinstance(value, str):
                return value
            if isinstance(value, dict):
                nested = _markdown(value)
                if nested:
                    return nested
    return ""


def _int(value: Any) -> int:
    match = re.search(r"-?[\d,]+", str(value or ""))
    return int(match.group(0).replace(",", "")) if match else 0


def _post_id(source: str, url: str, title: str, text: str) -> str:
    return hashlib.sha1(f"{source}|{url}|{title}|{text}".encode("utf-8")).hexdigest()


def _extract_inline_metric(text: str, pattern: str) -> int:
    match = re.search(pattern, text, re.IGNORECASE)
    return int(match.group(1).replace(",", "")) if match else 0


def _post_from_result(
    item: dict[str, Any],
    asset: AssetSpec,
    source: str,
    query: str,
    days: int,
) -> SocialPost | None:
    url = str(item.get("url") or item.get("link") or "")
    title = str(item.get("title") or "")
    text = str(item.get("description") or item.get("snippet") or item.get("text") or title).strip()
    raw_time = (
        item.get("published_date")
        or item.get("publishedDate")
        or item.get("published")
        or item.get("date")
        or item.get("timestamp")
    )
    timestamp = parse_to_utc(raw_time or "", "HKT")
    if raw_time and not within_lookback(timestamp, days):
        return None
    if not text and not title:
        return None

    combined = f"{title} {text}"
    likes = _int(item.get("likes", item.get("upvotes"))) or _extract_inline_metric(
        combined, r"([\d,]+)\s*(?:likes?|upvotes?|讚好)"
    )
    reposts = _int(item.get("reposts", item.get("shares"))) or _extract_inline_metric(
        combined, r"([\d,]+)\s*(?:reposts?|shares?|replies?|comments?|回覆)"
    )
    views = _int(item.get("views")) or _extract_inline_metric(
        combined, r"([\d,]+)\s*(?:views?|瀏覽)"
    )

    return SocialPost(
        post_id=_post_id(source, url, title, text),
        ticker=asset.ticker,
        exchange=asset.exchange,
        source=source,
        timestamp_utc=timestamp,
        author=str(item.get("author") or "anonymous"),
        author_followers=_int(item.get("author_followers", item.get("followers"))),
        title=title,
        text=text or title,
        likes=likes,
        reposts=reposts,
        views=views,
        query_matched=query,
        url=url,
        language="zh",
    )


def parse_hk_search_results(
    payload: Any,
    asset: AssetSpec,
    source: str = "lihkg",
    query: str = "",
    days: int = 10,
) -> list[SocialPost]:
    posts: list[SocialPost] = []
    for item in _items(payload):
        post = _post_from_result(item, asset, source, query, days)
        if post:
            posts.append(post)
    return posts


def _search_with_recency(
    client: FirecrawlCLI,
    query: str,
    asset: AssetSpec,
    source: str,
    days: int,
    limit: int = 6,
) -> list[SocialPost]:
    posts: list[SocialPost] = []
    for tbs in ("qdr:w", "qdr:m"):
        try:
            payload = client.search(query, sources="web", tbs=tbs, limit=limit)
            posts = parse_hk_search_results(payload, asset, source, query, days)
            if posts:
                return posts
        except Exception:
            continue
    return posts


def ingest_social_hk(client: FirecrawlCLI, asset: AssetSpec, days: int = 10) -> list[SocialPost]:
    """Ingest HKEX retail social sentiment from >= 2 sources (LIHKG, AAStocks/ETNet, Futu/Moomoo, Telegram)."""
    posts: list[SocialPost] = []
    terms = list(dict.fromkeys([*asset.keywords, asset.ticker, asset.name_local]))
    kw = "(" + " OR ".join(terms[:4]) + ")"

    # Source 1: LIHKG
    posts.extend(_search_with_recency(client, f"site:lihkg.com {kw}", asset, "lihkg", days, limit=6))

    # Source 2: AAStocks & ETNet comment/news boards
    posts.extend(
        _search_with_recency(
            client,
            f"(site:aastocks.com OR site:etnet.com.hk) {kw}",
            asset,
            "aastocks_etnet",
            days,
            limit=6,
        )
    )

    # Source 3: Futu / Moomoo Community
    posts.extend(
        _search_with_recency(
            client,
            f"(site:moomoo.com/community OR site:futunn.com) {kw}",
            asset,
            "futu_moomoo",
            days,
            limit=5,
        )
    )

    # Source 4 fallback: Telegram public HK channels if fewer than 2 sources yielded posts
    if len({p.source for p in posts}) < 2:
        posts.extend(
            _search_with_recency(
                client,
                f"site:t.me/s {kw}",
                asset,
                "telegram",
                days,
                limit=5,
            )
        )

    unique: dict[str, SocialPost] = {post.post_id: post for post in posts}
    return list(unique.values())


ingest_hk_social = ingest_social_hk
