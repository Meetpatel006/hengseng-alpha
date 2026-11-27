"""Strict no-lookahead UTC feature alignment between price bars, social posts, and news."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from hengseng.schemas import NewsArticle, PriceBar, SocialPost

from .sentiment import compute_engagement_weight, score_text
from .technicals import compute_technicals

TECHNICAL_FEATURES: list[str] = [
    "ret_1",
    "ret_3",
    "ret_5",
    "rsi_14",
    "atr_pct",
    "ema_spread",
    "vol_ratio",
    "bb_z",
]

SENTIMENT_FEATURES: list[str] = [
    "social_sent_24h",
    "news_sent_24h",
    "ews_24h",
    "mention_z",
    "retail_news_div",
    "sent_momentum",
]

ALL_FEATURES: list[str] = TECHNICAL_FEATURES + SENTIMENT_FEATURES


def _utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def build_feature_dataframe(
    bars: list[PriceBar],
    posts: list[SocialPost],
    news: list[NewsArticle],
) -> pd.DataFrame:
    """Build per-bar feature rows strictly enforcing timestamp_utc <= bar.timestamp_utc."""
    ordered = sorted(bars, key=lambda b: _utc(b.timestamp_utc))
    if not ordered:
        return pd.DataFrame(columns=["timestamp", "close", *ALL_FEATURES, "target_ret"])

    closes = np.array([b.close for b in ordered], dtype=float)
    scored_posts = [
        (
            _utc(p.timestamp_utc),
            p.sentiment_score
            if p.sentiment_score is not None
            else score_text(f"{p.title} {p.text}", p.language),
            compute_engagement_weight(p.likes, p.reposts, p.views, p.author_followers),
        )
        for p in posts
    ]
    scored_news = [
        (
            _utc(n.published_utc),
            n.sentiment_score
            if n.sentiment_score is not None
            else score_text(f"{n.title} {n.snippet} {n.full_text}"),
        )
        for n in news
    ]

    rows: list[dict[str, float | datetime]] = []
    mention_history: list[int] = []

    for i, bar in enumerate(ordered):
        ts = _utc(bar.timestamp_utc)
        tech = compute_technicals(ordered[: i + 1])

        w24_start = ts - timedelta(hours=24)
        w48_start = ts - timedelta(hours=48)

        recent_posts = [(sc, wt) for p_ts, sc, wt in scored_posts if w24_start <= p_ts <= ts]
        prior_posts = [sc for p_ts, sc, _ in scored_posts if w48_start <= p_ts < w24_start]
        recent_news = [sc for n_ts, sc in scored_news if w24_start <= n_ts <= ts]

        mention_count = len(recent_posts)
        mention_history.append(mention_count)
        trailing_counts = mention_history[-20:]
        m_mean = float(np.mean(trailing_counts)) if trailing_counts else 0.0
        m_std = float(np.std(trailing_counts)) if len(trailing_counts) > 1 else 0.0
        mention_z = float((mention_count - m_mean) / m_std) if m_std > 1e-6 else 0.0

        if recent_posts:
            p_scores = [sc for sc, _ in recent_posts]
            p_weights = [wt for _, wt in recent_posts]
            social_sent = float(np.mean(p_scores))
            ews_sent = float(np.average(p_scores, weights=p_weights)) if sum(p_weights) > 0 else social_sent
        else:
            social_sent = 0.0
            ews_sent = 0.0

        news_sent = float(np.mean(recent_news)) if recent_news else 0.0
        prior_sent = float(np.mean(prior_posts)) if prior_posts else 0.0
        sent_momentum = social_sent - prior_sent if (recent_posts or prior_posts) else 0.0
        retail_news_div = (social_sent - news_sent) if (recent_posts and recent_news) else 0.0

        target_ret = float(np.log(closes[i + 1] / closes[i])) if i + 1 < len(closes) else np.nan

        rows.append(
            {
                "timestamp": ts,
                "close": bar.close,
                "ret_1": float(np.log(bar.close / closes[i - 1])) if i >= 1 else 0.0,
                "ret_3": float(np.log(bar.close / closes[i - 3])) if i >= 3 else 0.0,
                "ret_5": float(np.log(bar.close / closes[i - 5])) if i >= 5 else 0.0,
                "rsi_14": float(tech["rsi_14"]),
                "atr_pct": float(tech["atr_14"]) / max(bar.close, 1e-9),
                "ema_spread": (float(tech["ema_9"]) - float(tech["ema_21"])) / max(bar.close, 1e-9),
                "vol_ratio": float(tech["vol_ratio"]),
                "bb_z": float(tech["bb_z"]),
                "social_sent_24h": social_sent,
                "news_sent_24h": news_sent,
                "ews_24h": ews_sent,
                "mention_z": float(np.clip(mention_z, -5.0, 5.0)),
                "retail_news_div": retail_news_div,
                "sent_momentum": sent_momentum,
                "target_ret": target_ret,
            }
        )

    return pd.DataFrame(rows)
