"""Pydantic schemas shared across ingestion, analytics, database, and FastAPI layers."""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field


class PriceBar(BaseModel):
    """Normalized OHLCV price bar aligned to UTC."""

    ticker: str
    exchange: Literal["HKEX", "KRX"]
    interval: Literal["1d", "60m"]
    timestamp_utc: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    adj_close: Optional[float] = None


class SocialPost(BaseModel):
    """Normalized social media / forum post with UTC timestamp and engagement metrics."""

    post_id: str
    ticker: str
    exchange: Literal["HKEX", "KRX"]
    source: str  # e.g., lihkg, aastocks_etnet, futu_moomoo, telegram, naver_finance, daum_finance, blind
    timestamp_utc: datetime
    author: str = "anonymous"
    author_followers: int = 0
    title: str = ""
    text: str
    likes: int = 0
    reposts: int = 0
    views: int = 0
    query_matched: str = ""
    url: str = ""
    language: str = "auto"
    sentiment_score: Optional[float] = None


class NewsArticle(BaseModel):
    """Normalized news article ingested via Firecrawl news search / scrape."""

    article_id: str
    ticker: str
    exchange: Literal["HKEX", "KRX"]
    source_domain: str = ""
    published_utc: datetime
    title: str
    snippet: str = ""
    full_text: str = ""
    url: str
    sentiment_score: Optional[float] = None


class SupportResistance(BaseModel):
    """Extracted support and resistance price levels."""

    support_1: float
    support_2: float
    resistance_1: float
    resistance_2: float
    pivot_point: float
    method: str = "swing_pivot_volume_atr"


class TickerSignal(BaseModel):
    """Extracted per-ticker signal summary combining price, social, news, and predictions."""

    ticker: str
    exchange: Literal["HKEX", "KRX"]
    asset_name: str
    asset_name_local: str
    sector: str
    currency: str
    current_price: float
    previous_close: float
    price_change_pct: float
    social_mentions: int
    news_mentions: int
    sources_used: list[str] = Field(default_factory=list)
    social_sentiment: float  # [-1, 1]
    news_sentiment: float  # [-1, 1]
    composite_sentiment: float  # [-1, 1]
    engagement_weighted_sentiment: float  # [-1, 1]
    retail_news_divergence: float
    mention_velocity_z: float
    direction: Literal["BULLISH", "BEARISH", "NEUTRAL"]
    position: Literal["LONG", "SHORT", "HOLD"]
    position_size_pct: float
    support_resistance: SupportResistance
    rsi_14: Optional[float] = None
    atr_14: Optional[float] = None
    ema_trend: str = "NEUTRAL"
    predicted_next_price: float
    predicted_return_pct: float
    prediction_ci_low: float
    prediction_ci_high: float
    model_name: str
    oos_directional_accuracy: Optional[float] = None
    oos_rmse: Optional[float] = None
    oos_mae: Optional[float] = None
    updated_at_utc: datetime


class ValidationFoldPoint(BaseModel):
    """Single out-of-sample walk-forward prediction vs actual record."""

    ticker: str
    exchange: Literal["HKEX", "KRX"]
    interval: str
    target_timestamp_utc: datetime
    actual_close: float
    predicted_close: float
    baseline_naive_close: float
    technical_only_close: float
    actual_return_pct: float
    predicted_return_pct: float
    model_name: str


class ValidationSummary(BaseModel):
    """Aggregate out-of-sample validation comparison for a ticker or exchange."""

    ticker: str
    exchange: Literal["HKEX", "KRX"]
    n_samples: int
    model_rmse: float
    model_mae: float
    model_mape_pct: float
    directional_accuracy_pct: float
    spearman_ic: float
    strategy_sharpe: float
    technical_only_rmse: float
    technical_only_dir_acc_pct: float
    naive_rmse: float
    sentiment_lift_rmse_pct: float
    feature_importances: dict[str, float] = Field(default_factory=dict)
