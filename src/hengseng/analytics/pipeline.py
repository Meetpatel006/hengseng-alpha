"""Analytics pipeline orchestrating sentiment scoring, OOS validation, and DB persistence."""

from __future__ import annotations

from typing import Any

from hengseng.config import ASSET_BY_TICKER
from hengseng.db import Database

from .predictor import train_and_predict_ticker
from .sentiment import score_text


def analyze_all(db: Database, tickers: list[str] | None = None) -> dict[str, Any]:
    """Score stored social/news items, run OOS validation & n+1 prediction, and persist signals."""
    db.init_db()
    target_tickers = tickers or list(ASSET_BY_TICKER.keys())
    result: dict[str, Any] = {
        "tickers_analyzed": [],
        "signals_updated": 0,
        "validation_points": 0,
        "errors": [],
    }

    for ticker in target_tickers:
        asset = ASSET_BY_TICKER.get(ticker)
        if asset is None:
            result["errors"].append(f"{ticker}: unknown ticker")
            continue

        try:
            bars_1d = db.get_price_bars(ticker, interval="1d", limit=1000)
            bars_60m = db.get_price_bars(ticker, interval="60m", limit=1500)
            posts = db.get_social_posts(ticker=ticker, limit=1000)
            news = db.get_news_articles(ticker=ticker, limit=1000)

            updated_posts = [
                p.model_copy(update={"sentiment_score": score_text(f"{p.title} {p.text}", p.language)})
                if p.sentiment_score is None
                else p
                for p in posts
            ]
            updated_news = [
                n.model_copy(
                    update={"sentiment_score": score_text(f"{n.title} {n.snippet} {n.full_text}")}
                )
                if n.sentiment_score is None
                else n
                for n in news
            ]

            if any(p.sentiment_score is None for p in posts):
                db.upsert_social_posts(updated_posts)
            if any(n.sentiment_score is None for n in news):
                db.upsert_news_articles(updated_news)

            signal, summary, points = train_and_predict_ticker(
                asset, bars_1d, bars_60m, updated_posts, updated_news
            )
            db.upsert_ticker_signal(signal)
            db.replace_validation(ticker, summary, points)

            result["tickers_analyzed"].append(ticker)
            result["signals_updated"] += 1
            result["validation_points"] += len(points)
        except Exception as exc:
            result["errors"].append(f"{ticker}: {exc}")

    return result
