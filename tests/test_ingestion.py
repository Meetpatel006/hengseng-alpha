from datetime import datetime, timezone

from hengseng.config import ASSET_BY_TICKER
from hengseng.db import Database
from hengseng.ingestion.market_data import parse_alexandria_bars
from hengseng.ingestion.news_scraper import parse_news_results
from hengseng.ingestion.orchestrator import ingest_all
from hengseng.ingestion.social_hk import parse_hk_search_results
from hengseng.ingestion.social_kr import parse_naver_posts
from hengseng.ingestion.timestamps import parse_to_utc
from hengseng.schemas import NewsArticle, PriceBar, SocialPost


def test_parse_timestamps_across_sources():
    now = datetime(2026, 11, 26, 8, 0, tzinfo=timezone.utc)
    assert parse_to_utc("2026-11-20T01:30:00Z") == datetime(2026, 11, 20, 1, 30, tzinfo=timezone.utc)
    assert parse_to_utc("4 minutes ago", now_utc=now) == datetime(2026, 11, 26, 7, 56, tzinfo=timezone.utc)
    assert parse_to_utc("오후 4:53", now_utc=now).hour == 7
    assert parse_to_utc("2026.11.25 16:53").hour == 7
    assert parse_to_utc("11. 25. 02:53", now_utc=now).hour == 17
    assert parse_to_utc("4分鐘前", now_utc=now) == datetime(2026, 11, 26, 7, 56, tzinfo=timezone.utc)
    assert parse_to_utc("2026-11-25 14:30", default_tz="HKT").hour == 6


def test_naver_markdown_extracts_posts():
    asset = ASSET_BY_TICKER["005930.KS"]
    table_markdown = """| 번호 | 제목 | 글쓴이 | 조회 | 글 등록 시간 |
|---|---|---|---:|---|
| 12 | [삼성전자 전망](https://finance.naver.com/item/board.naver?code=005930&nid=12) | 투자자 | 조회 321 | 2026.11.25 16:53 |
"""
    posts = parse_naver_posts(table_markdown, asset, days=10, now_utc=datetime(2026, 11, 26, tzinfo=timezone.utc))
    assert len(posts) == 1
    assert posts[0].title == "삼성전자 전망"
    assert posts[0].views == 321

    modern_markdown = """
- ![tasytr의 프로필 이미지](https://ssl.pstatic.net/avatar.png)
tasytr팔로우
  - 글 등록 시간오후 4:53
[**삼성전자 매수 가즈아** \\
반도체 호재](https://stock.naver.com/domestic/stock/005930/discussion/432897136?filter=all)
조회 42
"""
    modern_posts = parse_naver_posts(
        modern_markdown, asset, days=10, now_utc=datetime(2026, 11, 26, 8, 0, tzinfo=timezone.utc)
    )
    assert len(modern_posts) == 1
    assert modern_posts[0].author == "tasytr"
    assert modern_posts[0].views == 42
    assert "삼성전자 매수 가즈아" in modern_posts[0].text


def test_hk_search_and_news_nested_firecrawl_payloads():
    asset = ASSET_BY_TICKER["0700.HK"]
    payload = {
        "success": True,
        "data": {
            "web": [
                {
                    "title": "Tencent discussion",
                    "description": "bullish 12 likes 3 replies",
                    "url": "https://lihkg.com/thread/1",
                    "publishedDate": "2026-11-25T10:00:00Z",
                }
            ]
        },
    }
    posts = parse_hk_search_results(payload, asset, query="site:lihkg.com Tencent")
    assert len(posts) == 1
    assert posts[0].likes == 12
    assert posts[0].reposts == 3

    news_payload = {
        "success": True,
        "data": {
            "news": [
                {
                    "title": "Tencent AI Launch",
                    "url": "https://finance.biggo.com/news/1",
                    "date": "2 days ago",
                }
            ]
        },
    }
    news = parse_news_results(news_payload, asset, days=10)
    assert len(news) == 1
    assert news[0].source_domain == "finance.biggo.com"


def test_alexandria_bar_parsing():
    asset = ASSET_BY_TICKER["0700.HK"]
    payload = {
        "success": True,
        "data": {
            "alexandria": [
                {
                    "provider": "finance-yahoo-com",
                    "capability": "equities/history",
                    "data": {
                        "bars": [
                            {
                                "datetime": "2026-11-20T01:30:00Z",
                                "open": 500,
                                "high": 510,
                                "low": 495,
                                "close": 505,
                                "volume": 1000,
                            }
                        ]
                    },
                }
            ]
        },
    }
    bars = parse_alexandria_bars(payload, asset, "1d")
    assert len(bars) == 1
    assert bars[0].close == 505
    assert bars[0].timestamp_utc.tzinfo is not None


def test_ingest_all_persists_with_mocked_collectors(tmp_path, monkeypatch):
    asset = ASSET_BY_TICKER["0700.HK"]
    bar = PriceBar(
        ticker=asset.ticker,
        exchange=asset.exchange,
        interval="1d",
        timestamp_utc=datetime(2026, 11, 25, tzinfo=timezone.utc),
        open=1,
        high=2,
        low=1,
        close=2,
    )
    post = SocialPost(
        post_id="post-1",
        ticker=asset.ticker,
        exchange=asset.exchange,
        source="lihkg",
        timestamp_utc=bar.timestamp_utc,
        text="hello",
    )
    article = NewsArticle(
        article_id="article-1",
        ticker=asset.ticker,
        exchange=asset.exchange,
        published_utc=bar.timestamp_utc,
        title="headline",
        url="https://example.com/a",
    )

    class FakeClient:
        pass

    monkeypatch.setattr("hengseng.ingestion.orchestrator.FirecrawlCLI", FakeClient)
    monkeypatch.setattr("hengseng.ingestion.orchestrator.ingest_market_data", lambda client, a: [bar])
    monkeypatch.setattr("hengseng.ingestion.orchestrator.ingest_social_hk", lambda client, a, days: [post])
    monkeypatch.setattr("hengseng.ingestion.orchestrator.ingest_news", lambda client, a, days: [article])
    db = Database(tmp_path / "test.sqlite")
    result = ingest_all(db, tickers=[asset.ticker], max_workers=1)
    assert result["tickers_processed"] == [asset.ticker]
    assert result["price_bars"] == result["social_posts"] == result["news_articles"] == 1
    assert len(db.get_price_bars(asset.ticker)) == 1
    assert len(db.get_social_posts(asset.ticker)) == 1
    assert len(db.get_news_articles(asset.ticker)) == 1
