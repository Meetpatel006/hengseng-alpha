"""FastAPI integration tests for the HengSeng Sentiment Alpha Terminal."""

from __future__ import annotations

import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hengseng.db import Database
from hengseng.schemas import (
    NewsArticle,
    PriceBar,
    SocialPost,
    SupportResistance,
    TickerSignal,
    ValidationFoldPoint,
    ValidationSummary,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

def _make_db(tmp_path: Path) -> Database:
    db = Database(db_path=tmp_path / "test.db")
    db.init_db()
    return db


def _seed_db(db: Database) -> None:
    _NOW = datetime.now(timezone.utc)

    # TickerSignal – 0700.HK (HKEX)
    db.upsert_ticker_signal(
        TickerSignal(
            ticker="0700.HK",
            exchange="HKEX",
            asset_name="Tencent Holdings",
            asset_name_local="騰訊控股",
            sector="Technology & Gaming",
            currency="HKD",
            current_price=360.0,
            previous_close=355.0,
            price_change_pct=1.41,
            social_mentions=1250,
            news_mentions=42,
            sources_used=["lihkg", "aastocks_etnet", "telegram"],
            social_sentiment=0.35,
            news_sentiment=0.20,
            composite_sentiment=0.28,
            engagement_weighted_sentiment=0.31,
            retail_news_divergence=0.15,
            mention_velocity_z=1.8,
            direction="BULLISH",
            position="LONG",
            position_size_pct=60.0,
            support_resistance=SupportResistance(
                support_1=350.0,
                support_2=340.0,
                resistance_1=370.0,
                resistance_2=380.0,
                pivot_point=360.0,
            ),
            rsi_14=58.2,
            atr_14=6.5,
            ema_trend="BULLISH",
            predicted_next_price=367.5,
            predicted_return_pct=2.08,
            prediction_ci_low=358.0,
            prediction_ci_high=376.0,
            model_name="SentimentEnsemble_v1",
            oos_directional_accuracy=68.4,
            oos_rmse=4.21,
            oos_mae=3.10,
            updated_at_utc=_NOW,
        )
    )

    # TickerSignal – 005930.KS (KRX)
    db.upsert_ticker_signal(
        TickerSignal(
            ticker="005930.KS",
            exchange="KRX",
            asset_name="Samsung Electronics",
            asset_name_local="삼성전자",
            sector="Semiconductors & Electronics",
            currency="KRW",
            current_price=72000.0,
            previous_close=71500.0,
            price_change_pct=0.70,
            social_mentions=890,
            news_mentions=30,
            sources_used=["naver_finance", "daum_finance", "blind"],
            social_sentiment=0.18,
            news_sentiment=0.12,
            composite_sentiment=0.15,
            engagement_weighted_sentiment=0.17,
            retail_news_divergence=0.06,
            mention_velocity_z=0.9,
            direction="NEUTRAL",
            position="HOLD",
            position_size_pct=30.0,
            support_resistance=SupportResistance(
                support_1=70000.0,
                support_2=68000.0,
                resistance_1=74000.0,
                resistance_2=76000.0,
                pivot_point=72000.0,
            ),
            rsi_14=49.0,
            atr_14=1200.0,
            ema_trend="NEUTRAL",
            predicted_next_price=72500.0,
            predicted_return_pct=0.69,
            prediction_ci_low=70500.0,
            prediction_ci_high=74500.0,
            model_name="SentimentEnsemble_v1",
            oos_directional_accuracy=61.0,
            oos_rmse=850.0,
            oos_mae=620.0,
            updated_at_utc=_NOW,
        )
    )

    # PriceBars – 0700.HK 1d
    for d in range(10):
        base = 350.0 + d
        db.upsert_price_bars([
            PriceBar(
                ticker="0700.HK",
                exchange="HKEX",
                interval="1d",
                timestamp_utc=datetime(2026, 11, d + 1, 8, 0, tzinfo=timezone.utc),
                open=base,
                high=base + 5,
                low=base - 3,
                close=base + 2,
                volume=1_200_000.0,
            )
        ])

    # PriceBars – 0700.HK 60m
    for h in range(6):
        base = 358.0 + h * 0.5
        db.upsert_price_bars([
            PriceBar(
                ticker="0700.HK",
                exchange="HKEX",
                interval="60m",
                timestamp_utc=datetime(2026, 11, 10, h + 9, 0, tzinfo=timezone.utc),
                open=base,
                high=base + 1,
                low=base - 0.5,
                close=base + 0.3,
                volume=200_000.0,
            )
        ])

    # SocialPost
    db.upsert_social_posts([
        SocialPost(
            post_id="post-001",
            ticker="0700.HK",
            exchange="HKEX",
            source="lihkg",
            timestamp_utc=datetime(2026, 11, 10, 14, 30, tzinfo=timezone.utc),
            author="user_hk",
            author_followers=1200,
            title="Tencent Q3 results look strong",
            text="Net profit up 20% YoY, gaming revenue recovering nicely.",
            likes=340,
            reposts=55,
            views=12000,
            query_matched="騰訊",
            url="https://lihkg.com/thread/12345",
            language="zh",
            sentiment_score=0.72,
        ),
        SocialPost(
            post_id="post-002",
            ticker="005930.KS",
            exchange="KRX",
            source="naver_finance",
            timestamp_utc=datetime(2026, 11, 10, 9, 0, tzinfo=timezone.utc),
            author="invest_kr",
            author_followers=4500,
            title="삼성전자 반도체 업황 개선",
            text="HBM 수요 증가로 2026년 반도체 사업부 실적 개선 전망.",
            likes=890,
            reposts=120,
            views=35000,
            query_matched="삼성전자",
            url="https://finance.naver.com/item/news.nhn?code=005930",
            language="ko",
            sentiment_score=0.45,
        ),
    ])

    # NewsArticle
    db.upsert_news_articles([
        NewsArticle(
            article_id="art-001",
            ticker="0700.HK",
            exchange="HKEX",
            source_domain="bloomberg.com",
            published_utc=datetime(2026, 11, 10, 6, 0, tzinfo=timezone.utc),
            title="Tencent Posts Better-Than-Expected Gaming Revenue",
            snippet="Tencent Holdings saw gaming revenue rise 15% in Q3...",
            full_text="Tencent Holdings Ltd. posted better-than-expected gaming revenue...",
            url="https://bloomberg.com/tencent-q3",
            sentiment_score=0.60,
        )
    ])

    # ValidationSummary + ValidationFoldPoints for 0700.HK
    summary = ValidationSummary(
        ticker="0700.HK",
        exchange="HKEX",
        n_samples=20,
        model_rmse=4.21,
        model_mae=3.10,
        model_mape_pct=1.18,
        directional_accuracy_pct=68.4,
        spearman_ic=0.42,
        strategy_sharpe=1.35,
        technical_only_rmse=5.80,
        technical_only_dir_acc_pct=55.0,
        naive_rmse=8.10,
        sentiment_lift_rmse_pct=27.4,
        feature_importances={"rsi_14": 0.18, "social_sentiment": 0.15, "ema_trend": 0.12, "volume": 0.10},
    )
    fold_points = [
        ValidationFoldPoint(
            ticker="0700.HK",
            exchange="HKEX",
            interval="1d",
            target_timestamp_utc=datetime(2026, 11, d + 1, 8, 0, tzinfo=timezone.utc),
            actual_close=355.0 + d * 1.5,
            predicted_close=354.5 + d * 1.6,
            baseline_naive_close=355.0 + (d - 1) * 1.5 if d > 0 else 355.0,
            technical_only_close=354.0 + d * 1.4,
            actual_return_pct=1.5 if d > 0 else 0.0,
            predicted_return_pct=1.6 if d > 0 else 0.0,
            model_name="SentimentEnsemble_v1",
        )
        for d in range(5)
    ]
    db.replace_validation("0700.HK", summary, fold_points)

    # ValidationSummary for 005930.KS (no fold points)
    summary_kr = ValidationSummary(
        ticker="005930.KS",
        exchange="KRX",
        n_samples=15,
        model_rmse=850.0,
        model_mae=620.0,
        model_mape_pct=1.21,
        directional_accuracy_pct=61.0,
        spearman_ic=0.31,
        strategy_sharpe=0.95,
        technical_only_rmse=1100.0,
        technical_only_dir_acc_pct=50.0,
        naive_rmse=1500.0,
        sentiment_lift_rmse_pct=22.7,
        feature_importances={"social_sentiment": 0.20, "rsi_14": 0.14},
    )
    db.replace_validation("005930.KS", summary_kr, [])


@pytest.fixture()
def client():
    with tempfile.TemporaryDirectory() as tmpdir:
        db = _make_db(Path(tmpdir))
        _seed_db(db)

        from hengseng.api.app import app
        from hengseng.api.deps import get_db

        def override_get_db() -> Database:
            return db

        app.dependency_overrides[get_db] = override_get_db
        with TestClient(app) as c:
            yield c
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def test_root_returns_html(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "HengSeng" in resp.text


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert isinstance(data["assets"], int)
    assert data["assets"] >= 10  # 10 assets seeded by init_db
    assert isinstance(data["signals"], int)
    assert data["signals"] >= 2


def test_dashboard_all(client):
    resp = client.get("/api/dashboard?exchange=ALL&sort_by=mentions")
    assert resp.status_code == 200
    data = resp.json()
    assert "hkex" in data and "krx" in data
    hkex_tickers = [s["ticker"] for s in data["hkex"]["signals"]]
    assert "0700.HK" in hkex_tickers
    krx_tickers = [s["ticker"] for s in data["krx"]["signals"]]
    assert "005930.KS" in krx_tickers


def test_dashboard_hkex_only(client):
    resp = client.get("/api/dashboard?exchange=HKEX&sort_by=sentiment")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["hkex"]["signals"]) >= 1
    assert len(data["krx"]["signals"]) == 0


def test_dashboard_krx_only(client):
    resp = client.get("/api/dashboard?exchange=KRX&sort_by=return")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["hkex"]["signals"]) == 0
    assert len(data["krx"]["signals"]) >= 1


def test_asset_detail(client):
    resp = client.get("/api/assets/0700.HK")
    assert resp.status_code == 200
    data = resp.json()
    assert data["signal"]["ticker"] == "0700.HK"
    assert data["signal"]["exchange"] == "HKEX"
    assert len(data["bars_1d"]) >= 10
    assert len(data["bars_60m"]) >= 6
    assert data["validation_summary"] is not None
    assert data["validation_summary"]["directional_accuracy_pct"] == pytest.approx(68.4)
    assert len(data["validation_points"]) >= 5
    assert len(data["social_posts"]) >= 1
    assert len(data["news_articles"]) >= 1


def test_asset_detail_not_found(client):
    resp = client.get("/api/assets/FAKE.TICKER")
    assert resp.status_code == 404


def test_validation(client):
    resp = client.get("/api/validation")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["summaries"]) >= 2
    agg = data["aggregate"]
    assert agg["ensemble"]["mean_rmse"] is not None
    assert agg["technical_only"]["mean_dir_acc_pct"] is not None
    tickers = {s["ticker"] for s in data["summaries"]}
    assert "0700.HK" in tickers


def test_posts(client):
    resp = client.get("/api/posts?ticker=0700.HK&limit=10")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] >= 1
    assert all(p["ticker"] == "0700.HK" for p in data["posts"])


def test_posts_by_exchange(client):
    resp = client.get("/api/posts?exchange=KRX&limit=10")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] >= 1
    assert all(p["exchange"] == "KRX" for p in data["posts"])


def test_posts_by_source(client):
    resp = client.get("/api/posts?source=lihkg&limit=10")
    assert resp.status_code == 200
    data = resp.json()
    assert all(p["source"] == "lihkg" for p in data["posts"])


def test_news(client):
    resp = client.get("/api/news?ticker=0700.HK&limit=10")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] >= 1
    assert all(a["ticker"] == "0700.HK" for a in data["articles"])


def test_news_all(client):
    resp = client.get("/api/news?limit=50")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data["articles"], list)
