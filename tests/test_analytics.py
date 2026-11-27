"""Unit and integration tests for sentiment NLP, technicals, OOS validation, and DB pipeline."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from hengseng.analytics.features import build_feature_dataframe
from hengseng.analytics.pipeline import analyze_all
from hengseng.analytics.predictor import train_and_predict_ticker
from hengseng.analytics.sentiment import compute_engagement_weight, score_text
from hengseng.analytics.technicals import extract_support_resistance
from hengseng.config import ASSET_BY_TICKER
from hengseng.db import Database
from hengseng.schemas import NewsArticle, PriceBar, SocialPost


def _make_bar(idx: int, ticker: str = "0700.HK", exchange: str = "HKEX") -> PriceBar:
    close = 340.0 + idx * 0.4 + float(np.sin(idx / 3.0)) * 2.5
    return PriceBar(
        ticker=ticker,
        exchange=exchange,
        interval="1d",
        timestamp_utc=datetime(2026, 9, 1, 1, 30, tzinfo=timezone.utc) + timedelta(days=idx),
        open=close - 0.5,
        high=close + 2.0,
        low=close - 2.0,
        close=close,
        volume=1_000_000 + idx * 10_000,
    )


def test_multilingual_sentiment_and_engagement() -> None:
    assert score_text("bullish breakout and strong rally") > 0.3
    assert score_text("not bullish at all, downgrade risk") < 0.0
    assert score_text("爆升 利好 買入") > 0.5
    assert score_text("暴跌 斬倉 散水") < -0.5
    assert score_text("급등 호재 가즈아") > 0.5
    assert score_text("폭락 악재 손절") < -0.5

    low_reach = compute_engagement_weight(likes=1, reposts=0, views=10, followers=10)
    high_reach = compute_engagement_weight(likes=50, reposts=20, views=5000, followers=50000)
    assert high_reach > low_reach


def test_strict_no_lookahead_alignment() -> None:
    bars = [_make_bar(i) for i in range(40)]
    future_post = SocialPost(
        post_id="p_future",
        ticker="0700.HK",
        exchange="HKEX",
        source="lihkg",
        timestamp_utc=bars[10].timestamp_utc + timedelta(hours=2),
        text="bullish breakout surge",
        likes=20,
    )
    df = build_feature_dataframe(bars, [future_post], [])
    assert df.loc[10, "social_sent_24h"] == 0.0
    assert df.loc[11, "social_sent_24h"] > 0.0


def test_support_resistance_and_oos_validation() -> None:
    bars = [_make_bar(i) for i in range(50)]
    sr = extract_support_resistance(bars, bars[-1].close)
    assert sr.support_2 <= sr.support_1 <= bars[-1].close <= sr.resistance_1 <= sr.resistance_2

    signal, summary, points = train_and_predict_ticker(
        ASSET_BY_TICKER["0700.HK"], bars, [], [], []
    )
    assert summary.n_samples == len(points) > 0
    assert summary.naive_rmse >= 0.0
    assert abs(sum(summary.feature_importances.values()) - 1.0) < 0.02
    assert signal.prediction_ci_low <= signal.predicted_next_price <= signal.prediction_ci_high


def test_analyze_all_database_roundtrip(tmp_path: Path) -> None:
    db = Database(db_path=tmp_path / "analytics_test.db")
    db.init_db()

    bars = [_make_bar(i) for i in range(45)]
    posts = [
        SocialPost(
            post_id=f"post_{i}",
            ticker="0700.HK",
            exchange="HKEX",
            source="lihkg" if i % 2 == 0 else "aastocks_etnet",
            timestamp_utc=bars[-5 + (i % 5)].timestamp_utc - timedelta(hours=1),
            author=f"user_{i}",
            author_followers=100 * (i + 1),
            text="騰訊 爆升 利好 breakout" if i % 2 == 0 else "Tencent rally buyback",
            likes=10 + i,
            reposts=2,
            views=500,
        )
        for i in range(6)
    ]
    news = [
        NewsArticle(
            article_id="news_1",
            ticker="0700.HK",
            exchange="HKEX",
            source_domain="reuters.com",
            published_utc=bars[-2].timestamp_utc,
            title="Tencent earnings beat estimates with strong gaming growth",
            url="https://example.com/tencent-news",
        )
    ]
    db.upsert_price_bars(bars)
    db.upsert_social_posts(posts)
    db.upsert_news_articles(news)

    res = analyze_all(db, tickers=["0700.HK"])
    assert res["tickers_analyzed"] == ["0700.HK"]
    assert res["signals_updated"] == 1
    assert res["validation_points"] > 0
    assert res["errors"] == []

    saved_signal = db.get_ticker_signal("0700.HK")
    assert saved_signal is not None
    assert saved_signal.social_mentions == 6
    assert saved_signal.news_mentions == 1
    assert saved_signal.social_sentiment > 0
    assert len(db.get_validation_summaries()) == 1
    assert len(db.get_validation_points("0700.HK")) == res["validation_points"]
