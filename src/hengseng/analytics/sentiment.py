"""Multilingual financial sentiment scoring (English, Traditional Chinese/Cantonese, Korean)."""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import numpy as np

from hengseng.schemas import NewsArticle, SocialPost

POS_TERMS: dict[str, float] = {
    # English
    "bullish": 2.0,
    "rally": 2.0,
    "breakout": 2.0,
    "beat": 1.5,
    "upgrade": 2.0,
    "buy": 1.5,
    "surge": 2.0,
    "soar": 2.5,
    "outperform": 2.0,
    "buyback": 1.5,
    "dividend": 1.0,
    "growth": 1.2,
    "profit": 1.2,
    "upside": 1.5,
    "rebound": 1.5,
    "strong": 1.2,
    # Traditional Chinese / Cantonese (HKEX)
    "升": 1.2,
    "爆升": 3.0,
    "大升": 2.5,
    "買入": 2.0,
    "加倉": 2.0,
    "牛": 1.2,
    "利好": 2.0,
    "突破": 2.0,
    "看漲": 2.0,
    "睇好": 2.0,
    "賺": 1.2,
    "回購": 1.8,
    "目標價": 1.0,
    "反彈": 1.5,
    "強勢": 1.5,
    "破頂": 2.5,
    # Korean (KRX)
    "상승": 1.5,
    "급등": 2.8,
    "폭등": 3.0,
    "매수": 2.0,
    "호재": 2.2,
    "가즈아": 2.2,
    "돌파": 2.0,
    "반등": 1.5,
    "흑자": 2.0,
    "신고가": 2.5,
    "강세": 1.5,
    "실적개선": 2.0,
    "저점매수": 1.8,
}

NEG_TERMS: dict[str, float] = {
    # English
    "bearish": -2.0,
    "crash": -3.0,
    "dump": -2.2,
    "downgrade": -2.0,
    "miss": -1.5,
    "sell": -1.5,
    "plunge": -2.8,
    "drop": -1.5,
    "slump": -2.0,
    "risk": -0.8,
    "warning": -1.5,
    "loss": -1.5,
    "cut": -1.2,
    "downside": -1.5,
    "weak": -1.2,
    # Traditional Chinese / Cantonese (HKEX)
    "跌": -1.2,
    "暴跌": -3.0,
    "大跌": -2.5,
    "斬倉": -2.2,
    "止蝕": -1.2,
    "熊": -1.2,
    "利淡": -2.0,
    "看空": -2.0,
    "睇淡": -2.0,
    "垃圾": -2.0,
    "崩": -3.0,
    "散水": -2.2,
    "插水": -2.5,
    "沽空": -1.8,
    "破底": -2.5,
    # Korean (KRX)
    "하락": -1.5,
    "급락": -2.8,
    "폭락": -3.0,
    "매도": -1.5,
    "악재": -2.2,
    "떡락": -3.0,
    "손절": -1.5,
    "공매도": -2.0,
    "적자": -2.0,
    "물렸다": -1.8,
    "개미털기": -1.2,
    "신저가": -2.5,
    "약세": -1.5,
    "하한가": -3.0,
}

ALL_TERMS = {**POS_TERMS, **NEG_TERMS}
NEGATORS = ("not ", "no ", "never ", "n't ", "唔", "不", "無", "没有", "沒", "안", "못")


def _aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def score_text(text: str, language: str = "auto") -> float:
    """Compute a deterministic sentiment polarity score in [-1.0, 1.0]."""
    if not text or not text.strip():
        return 0.0
    lowered = text.lower()
    total = 0.0
    for term, weight in ALL_TERMS.items():
        if term not in lowered:
            continue
        if term.isascii():
            matches = list(re.finditer(rf"(?<![a-z]){re.escape(term)}(?![a-z])", lowered))
        else:
            matches = list(re.finditer(re.escape(term), lowered))
        if not matches:
            continue
        for m in matches:
            window_before = lowered[max(0, m.start() - 14) : m.start()]
            flip = -1.0 if any(neg in window_before for neg in NEGATORS) else 1.0
            total += weight * flip
    return float(np.tanh(total / 3.0))


def compute_engagement_weight(likes: int, reposts: int, views: int, followers: int) -> float:
    """Weight a post by engagement activity and author reach (bounded in [0.25, 8.0])."""
    activity = max(0, likes) + 2.0 * max(0, reposts) + 0.02 * max(0, views)
    reach_boost = 1.0 + 0.15 * float(np.log1p(max(0, followers)))
    raw = (0.5 + float(np.log1p(activity))) * reach_boost
    return float(np.clip(raw, 0.25, 8.0))


def aggregate_sentiment(
    posts: list[SocialPost],
    news: list[NewsArticle],
    now_utc: datetime | None = None,
) -> dict[str, float]:
    """Aggregate social & news sentiment metrics up to now_utc."""
    now = _aware(now_utc or datetime.now(timezone.utc))
    valid_posts = [p for p in posts if _aware(p.timestamp_utc) <= now]
    valid_news = [n for n in news if _aware(n.published_utc) <= now]

    post_scores = [
        p.sentiment_score
        if p.sentiment_score is not None
        else score_text(f"{p.title} {p.text}", p.language)
        for p in valid_posts
    ]
    news_scores = [
        n.sentiment_score
        if n.sentiment_score is not None
        else score_text(f"{n.title} {n.snippet} {n.full_text}")
        for n in valid_news
    ]

    social_sent = float(np.mean(post_scores)) if post_scores else 0.0
    news_sent = float(np.mean(news_scores)) if news_scores else 0.0

    if post_scores:
        weights = [
            compute_engagement_weight(p.likes, p.reposts, p.views, p.author_followers)
            for p in valid_posts
        ]
        ew_sent = float(np.average(post_scores, weights=weights)) if sum(weights) > 0 else social_sent
    else:
        ew_sent = 0.0

    # 24h vs 10d hourly mention velocity z-score
    if valid_posts:
        recent_24h = sum(
            1 for p in valid_posts if now - timedelta(hours=24) <= _aware(p.timestamp_utc) <= now
        )
        daily_counts = [
            sum(
                1
                for p in valid_posts
                if now - timedelta(days=d + 1) <= _aware(p.timestamp_utc) < now - timedelta(days=d)
            )
            for d in range(10)
        ]
        mean_c = float(np.mean(daily_counts))
        std_c = float(np.std(daily_counts))
        mention_z = float((recent_24h - mean_c) / std_c) if std_c > 1e-6 else float(recent_24h - mean_c)
    else:
        mention_z = 0.0

    if post_scores and news_scores:
        composite = 0.55 * ew_sent + 0.45 * news_sent
    elif post_scores:
        composite = ew_sent
    else:
        composite = news_sent

    return {
        "social_sentiment": round(social_sent, 4),
        "news_sentiment": round(news_sent, 4),
        "composite_sentiment": round(composite, 4),
        "engagement_weighted_sentiment": round(ew_sent, 4),
        "retail_news_divergence": round(social_sent - news_sent, 4),
        "mention_velocity_z": round(float(np.clip(mention_z, -5.0, 5.0)), 4),
    }
