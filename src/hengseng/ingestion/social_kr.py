"""Korean stock-board and social ingestion via Firecrawl."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from hengseng.config import AssetSpec
from hengseng.schemas import SocialPost

from .firecrawl_client import FirecrawlCLI
from .social_hk import _int, _items, _markdown, _post_id
from .timestamps import parse_to_utc, within_lookback


def _parse_naver_table_rows(
    markdown: str,
    asset: AssetSpec,
    days: int,
    now_utc: Any,
) -> list[SocialPost]:
    output: list[SocialPost] = []
    for line in markdown.splitlines():
        if not line.strip() or line.lstrip().startswith(("#", ">")):
            continue
        date_match = re.search(
            r"(20\d{2}[./-]\d{1,2}[./-]\d{1,2}\s+\d{1,2}:\d{2}(?::\d{2})?|"
            r"\d{1,2}[./-]\s*\d{1,2}\.?\s+\d{1,2}:\d{2})",
            line,
        )
        if not date_match or ("글 등록 시간" in line and not re.search(r"\[[^\]]+\]\(", line)):
            continue
        timestamp = parse_to_utc(date_match.group(1), "KST", now_utc)
        if not within_lookback(timestamp, days, now_utc):
            continue
        link = re.search(r"\[([^\]]+)\]\(([^)]+)\)", line)
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        title = link.group(1).strip() if link else (cells[0] if cells else "")
        url = link.group(2).strip() if link else ""
        views = _int(next((c for c in cells if "조회" in c), 0))
        author = next(
            (c for c in cells if c not in {title, date_match.group(1)} and "조회" not in c),
            "anonymous",
        )
        output.append(
            SocialPost(
                post_id=hashlib.sha1(f"naver|{url}|{date_match.group(1)}|{title}".encode()).hexdigest(),
                ticker=asset.ticker,
                exchange=asset.exchange,
                source="naver_finance",
                timestamp_utc=timestamp,
                author=author,
                title=title,
                text=title or "Naver stock discussion post",
                views=views,
                query_matched=asset.code,
                url=url,
                language="ko",
            )
        )
    return output


def _parse_naver_discussion_blocks(
    markdown: str,
    asset: AssetSpec,
    days: int,
    now_utc: Any,
) -> list[SocialPost]:
    """Parse modern stock.naver.com multi-line discussion blocks (including multi-line links)."""
    output: list[SocialPost] = []
    # Split into blocks starting at each profile image avatar
    blocks = re.split(r"(?=^-\s+!\[.+?의 프로필 이미지\])", markdown, flags=re.MULTILINE)
    for block in blocks:
        if "의 프로필 이미지" not in block:
            continue
        m_auth = re.search(r"!\[(.+?)의 프로필 이미지\]", block)
        author = m_auth.group(1).strip() if m_auth else "anonymous"

        m_time = re.search(r"글 등록 시간([^\n]+)", block)
        raw_time = m_time.group(1).strip().replace("\\.", ".") if m_time else ""
        ts = parse_to_utc(raw_time, "KST", now_utc)
        if raw_time and not within_lookback(ts, days, now_utc):
            continue

        m_disc = re.search(
            r"\[(.*?)\]\((https://stock\.naver\.com/domestic/stock/\d+/discussion/\d+[^)]*)\)",
            block,
            re.DOTALL,
        )
        if not m_disc:
            continue
        raw_text = m_disc.group(1).replace("**", "").replace("\\", " ")
        clean_text = re.sub(r"\s+", " ", raw_text).strip()
        url = m_disc.group(2).strip()
        if not clean_text:
            continue

        m_views = re.search(r"조회\s+([\d,]+)", block)
        views = _int(m_views.group(1)) if m_views else 0

        output.append(
            SocialPost(
                post_id=hashlib.sha1(f"naver|{url}".encode()).hexdigest(),
                ticker=asset.ticker,
                exchange=asset.exchange,
                source="naver_finance",
                timestamp_utc=ts,
                author=author,
                title=clean_text[:120],
                text=clean_text,
                views=views,
                query_matched=asset.code,
                url=url,
                language="ko",
            )
        )
    return output


def parse_naver_posts(
    markdown: str,
    asset: AssetSpec,
    days: int = 10,
    now_utc: Any = None,
) -> list[SocialPost]:
    """Extract Naver Finance 종목토론실 posts from either modern or table markdown."""
    posts = _parse_naver_discussion_blocks(markdown, asset, days, now_utc)
    if not posts:
        posts = _parse_naver_table_rows(markdown, asset, days, now_utc)
    unique = {p.post_id: p for p in posts}
    return list(unique.values())


def _search_posts(payload: Any, asset: AssetSpec, source: str, query: str, days: int) -> list[SocialPost]:
    output: list[SocialPost] = []
    for item in _items(payload):
        raw_time = (
            item.get("published_date")
            or item.get("publishedDate")
            or item.get("published")
            or item.get("date")
            or ""
        )
        timestamp = parse_to_utc(raw_time, "KST")
        if raw_time and not within_lookback(timestamp, days):
            continue
        title = str(item.get("title") or "")
        text = str(item.get("description") or item.get("snippet") or title).strip()
        if not text:
            continue
        url = str(item.get("url") or item.get("link") or "")
        output.append(
            SocialPost(
                post_id=_post_id(source, url, title, text),
                ticker=asset.ticker,
                exchange=asset.exchange,
                source=source,
                timestamp_utc=timestamp,
                title=title,
                text=text,
                author=str(item.get("author") or "anonymous"),
                views=_int(item.get("views")),
                likes=_int(item.get("likes")),
                query_matched=query,
                url=url,
                language="ko",
            )
        )
    return output


def _search_kr_source(
    client: FirecrawlCLI,
    query: str,
    asset: AssetSpec,
    source: str,
    days: int,
    limit: int = 6,
) -> list[SocialPost]:
    for tbs in ("qdr:w", "qdr:m"):
        try:
            posts = _search_posts(client.search(query, sources="web", tbs=tbs, limit=limit), asset, source, query, days)
            if posts:
                return posts
        except Exception:
            continue
    return []


def ingest_social_kr(client: FirecrawlCLI, asset: AssetSpec, days: int = 10) -> list[SocialPost]:
    """Ingest KRX retail social sentiment from >= 2 sources (Naver Finance, Daum Finance, Blind, Telegram)."""
    posts: list[SocialPost] = []

    try:
        naver_md = client.scrape_markdown(
            f"https://finance.naver.com/item/board.naver?code={asset.code}"
        )
        posts.extend(parse_naver_posts(_markdown(naver_md), asset, days)[:15])
    except Exception:
        pass

    posts.extend(
        _search_kr_source(
            client,
            f"(site:finance.daum.net OR site:v.daum.net) ({asset.name_local} OR {asset.code})",
            asset,
            "daum_finance",
            days,
            limit=6,
        )
    )

    posts.extend(
        _search_kr_source(
            client,
            f"site:teamblind.com ({asset.name_en} OR {asset.name_local})",
            asset,
            "blind",
            days,
            limit=4,
        )
    )
    if len({p.source for p in posts}) < 2:
        posts.extend(
            _search_kr_source(
                client,
                f"site:t.me/s ({asset.name_local} OR {asset.code})",
                asset,
                "telegram",
                days,
                limit=5,
            )
        )

    unique = {post.post_id: post for post in posts}
    return list(unique.values())


ingest_kr_social = ingest_social_kr
