"""API route handlers for the HengSeng Sentiment Alpha Terminal."""

from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from pathlib import Path
from pydantic import BaseModel

from hengseng.api.deps import get_db
from hengseng.db import Database

router = APIRouter()

# Templates loaded from the same directory structure as app.py
_TEMPLATES_DIR = Path(__file__).parent / "templates"
templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))


# ---------------------------------------------------------------------------
# Helper: sort signals
# ---------------------------------------------------------------------------

SORT_KEY_MAP = {
    "mentions": lambda s: s.social_mentions,
    "sentiment": lambda s: s.composite_sentiment,
    "return": lambda s: s.predicted_return_pct,
    "direction": lambda s: {"BULLISH": 2, "NEUTRAL": 1, "BEARISH": 0}.get(s.direction, 0),
}


def _sort_signals(signals, sort_by: str):
    key_fn = SORT_KEY_MAP.get(sort_by, SORT_KEY_MAP["mentions"])
    return sorted(signals, key=key_fn, reverse=True)


def _signal_to_dict(s, sparkline: list[float] | None = None) -> dict:
    return {
        "ticker": s.ticker,
        "exchange": s.exchange,
        "asset_name": s.asset_name,
        "asset_name_local": s.asset_name_local,
        "sector": s.sector,
        "currency": s.currency,
        "current_price": s.current_price,
        "previous_close": s.previous_close,
        "price_change_pct": s.price_change_pct,
        "social_mentions": s.social_mentions,
        "news_mentions": s.news_mentions,
        "sources_used": s.sources_used,
        "social_sentiment": s.social_sentiment,
        "news_sentiment": s.news_sentiment,
        "composite_sentiment": s.composite_sentiment,
        "engagement_weighted_sentiment": s.engagement_weighted_sentiment,
        "retail_news_divergence": s.retail_news_divergence,
        "mention_velocity_z": s.mention_velocity_z,
        "direction": s.direction,
        "position": s.position,
        "position_size_pct": s.position_size_pct,
        "support_resistance": s.support_resistance.model_dump(),
        "rsi_14": s.rsi_14,
        "atr_14": s.atr_14,
        "ema_trend": s.ema_trend,
        "predicted_next_price": s.predicted_next_price,
        "predicted_return_pct": s.predicted_return_pct,
        "prediction_ci_low": s.prediction_ci_low,
        "prediction_ci_high": s.prediction_ci_high,
        "model_name": s.model_name,
        "oos_directional_accuracy": s.oos_directional_accuracy,
        "oos_rmse": s.oos_rmse,
        "oos_mae": s.oos_mae,
        "updated_at_utc": s.updated_at_utc.isoformat(),
        "sparkline": sparkline or [],
    }


def _bar_to_dict(b) -> dict:
    return {
        "ticker": b.ticker,
        "exchange": b.exchange,
        "interval": b.interval,
        "timestamp_utc": b.timestamp_utc.isoformat(),
        "open": b.open,
        "high": b.high,
        "low": b.low,
        "close": b.close,
        "volume": b.volume,
        "adj_close": b.adj_close,
    }


def _post_to_dict(p) -> dict:
    return {
        "post_id": p.post_id,
        "ticker": p.ticker,
        "exchange": p.exchange,
        "source": p.source,
        "timestamp_utc": p.timestamp_utc.isoformat(),
        "author": p.author,
        "author_followers": p.author_followers,
        "title": p.title,
        "text": p.text,
        "likes": p.likes,
        "reposts": p.reposts,
        "views": p.views,
        "query_matched": p.query_matched,
        "url": p.url,
        "language": p.language,
        "sentiment_score": p.sentiment_score,
    }


def _article_to_dict(a) -> dict:
    return {
        "article_id": a.article_id,
        "ticker": a.ticker,
        "exchange": a.exchange,
        "source_domain": a.source_domain,
        "published_utc": a.published_utc.isoformat(),
        "title": a.title,
        "snippet": a.snippet,
        "url": a.url,
        "sentiment_score": a.sentiment_score,
    }


def _validation_summary_to_dict(v) -> dict:
    return {
        "ticker": v.ticker,
        "exchange": v.exchange,
        "n_samples": v.n_samples,
        "model_rmse": v.model_rmse,
        "model_mae": v.model_mae,
        "model_mape_pct": v.model_mape_pct,
        "directional_accuracy_pct": v.directional_accuracy_pct,
        "spearman_ic": v.spearman_ic,
        "strategy_sharpe": v.strategy_sharpe,
        "technical_only_rmse": v.technical_only_rmse,
        "technical_only_dir_acc_pct": v.technical_only_dir_acc_pct,
        "naive_rmse": v.naive_rmse,
        "sentiment_lift_rmse_pct": v.sentiment_lift_rmse_pct,
        "feature_importances": v.feature_importances,
    }


def _validation_point_to_dict(p) -> dict:
    return {
        "ticker": p.ticker,
        "exchange": p.exchange,
        "interval": p.interval,
        "target_timestamp_utc": p.target_timestamp_utc.isoformat(),
        "actual_close": p.actual_close,
        "predicted_close": p.predicted_close,
        "baseline_naive_close": p.baseline_naive_close,
        "technical_only_close": p.technical_only_close,
        "actual_return_pct": p.actual_return_pct,
        "predicted_return_pct": p.predicted_return_pct,
        "model_name": p.model_name,
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@router.get("/", response_class=HTMLResponse, include_in_schema=False)
async def dashboard_page(request: Request):
    return templates.TemplateResponse(request=request, name="dashboard.html")


@router.get("/api/health")
async def health(db: Database = Depends(get_db)):
    with db.connect() as conn:
        assets = conn.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
        signals = conn.execute("SELECT COUNT(*) FROM ticker_signals").fetchone()[0]
    latest = db.get_latest_run()
    return {"status": "ok", "assets": assets, "signals": signals, "latest_run": latest}


@router.get("/api/dashboard")
async def dashboard_data(
    exchange: str = Query("ALL"),
    sort_by: str = Query("mentions"),
    db: Database = Depends(get_db),
):
    exc_filter = None if exchange == "ALL" else exchange
    all_signals = db.get_ticker_signals(exchange=exc_filter)
    latest = db.get_latest_run()

    hkex_signals = [s for s in all_signals if s.exchange == "HKEX"]
    krx_signals = [s for s in all_signals if s.exchange == "KRX"]

    if exc_filter == "HKEX":
        krx_signals = []
    elif exc_filter == "KRX":
        hkex_signals = []

    val_map: dict[str, Any] = {}
    try:
        val_map = {v.ticker: v for v in db.get_validation_summaries()}
    except Exception:
        pass

    def exchange_kpis(signals):
        if not signals:
            return {
                "ticker_count": 0,
                "total_mentions": 0,
                "avg_sentiment": 0.0,
                "mean_dir_accuracy": None,
                "mean_rmse_lift": None,
            }
        total_mentions = sum(s.social_mentions for s in signals)
        avg_sentiment = sum(s.composite_sentiment for s in signals) / len(signals)
        dir_accs = [s.oos_directional_accuracy for s in signals if s.oos_directional_accuracy is not None]
        rmse_lifts = [val_map[s.ticker].sentiment_lift_rmse_pct for s in signals if s.ticker in val_map]
        return {
            "ticker_count": len(signals),
            "total_mentions": total_mentions,
            "avg_sentiment": round(avg_sentiment, 4),
            "mean_dir_accuracy": round(sum(dir_accs) / len(dir_accs), 2) if dir_accs else None,
            "mean_rmse_lift": round(sum(rmse_lifts) / len(rmse_lifts), 2) if rmse_lifts else None,
        }

    hkex_sorted = _sort_signals(hkex_signals, sort_by)
    krx_sorted = _sort_signals(krx_signals, sort_by)

    def _spark(ticker: str) -> list[float]:
        bars = db.get_price_bars(ticker, interval="1d", limit=30)
        return [round(b.close, 2) for b in bars[-16:]]

    return {
        "exchange_filter": exchange,
        "sort_by": sort_by,
        "latest_run": latest,
        "hkex": {
            "kpis": exchange_kpis(hkex_signals),
            "signals": [_signal_to_dict(s, _spark(s.ticker)) for s in hkex_sorted],
        },
        "krx": {
            "kpis": exchange_kpis(krx_signals),
            "signals": [_signal_to_dict(s, _spark(s.ticker)) for s in krx_sorted],
        },
    }


@router.get("/api/assets/{ticker}")
async def asset_detail(ticker: str, db: Database = Depends(get_db)):
    signal = db.get_ticker_signal(ticker)
    if not signal:
        raise HTTPException(status_code=404, detail=f"Ticker '{ticker}' not found")
    bars_1d = db.get_price_bars(ticker, interval="1d")
    bars_60m = db.get_price_bars(ticker, interval="60m")
    posts = db.get_social_posts(ticker=ticker)
    articles = db.get_news_articles(ticker=ticker)
    summaries = db.get_validation_summaries()
    val_summary = next((v for v in summaries if v.ticker == ticker), None)
    val_points = db.get_validation_points(ticker)
    return {
        "signal": _signal_to_dict(signal),
        "bars_1d": [_bar_to_dict(b) for b in bars_1d],
        "bars_60m": [_bar_to_dict(b) for b in bars_60m],
        "validation_summary": _validation_summary_to_dict(val_summary) if val_summary else None,
        "validation_points": [_validation_point_to_dict(p) for p in val_points],
        "social_posts": [_post_to_dict(p) for p in posts],
        "news_articles": [_article_to_dict(a) for a in articles],
    }


@router.get("/api/validation")
async def validation(db: Database = Depends(get_db)):
    summaries = db.get_validation_summaries()
    all_summaries = [_validation_summary_to_dict(v) for v in summaries]

    def _mean(lst):
        return round(sum(lst) / len(lst), 4) if lst else None

    ensemble_rmse = [v.model_rmse for v in summaries]
    tech_rmse = [v.technical_only_rmse for v in summaries]
    naive_rmse = [v.naive_rmse for v in summaries]
    ensemble_dir = [v.directional_accuracy_pct for v in summaries]
    tech_dir = [v.technical_only_dir_acc_pct for v in summaries]
    lift_pct = [v.sentiment_lift_rmse_pct for v in summaries]

    aggregate = {
        "ensemble": {
            "mean_rmse": _mean(ensemble_rmse),
            "mean_dir_acc_pct": _mean(ensemble_dir),
        },
        "technical_only": {
            "mean_rmse": _mean(tech_rmse),
            "mean_dir_acc_pct": _mean(tech_dir),
        },
        "naive": {
            "mean_rmse": _mean(naive_rmse),
        },
        "mean_sentiment_lift_rmse_pct": _mean(lift_pct),
    }

    return {"summaries": all_summaries, "aggregate": aggregate}


@router.get("/api/posts")
async def social_posts(
    ticker: Optional[str] = Query(None),
    exchange: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    db: Database = Depends(get_db),
):
    posts = db.get_social_posts(ticker=ticker, exchange=exchange, source=source, limit=limit)
    return {"posts": [_post_to_dict(p) for p in posts], "count": len(posts)}


@router.get("/api/news")
async def news_articles(
    ticker: Optional[str] = Query(None),
    exchange: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=500),
    db: Database = Depends(get_db),
):
    articles = db.get_news_articles(ticker=ticker, exchange=exchange, limit=limit)
    return {"articles": [_article_to_dict(a) for a in articles], "count": len(articles)}


# ---------------------------------------------------------------------------
# Pipeline run model
# ---------------------------------------------------------------------------

class PipelineRunRequest(BaseModel):
    mode: Literal["full", "ingest", "analyze"] = "full"
    tickers: Optional[list[str]] = None
    days: int = 10


def _run_pipeline(db: Database, mode: str, tickers: Optional[list[str]], days: int, run_id: int):
    """Executed in a background thread."""
    details: dict[str, Any] = {}
    try:
        if mode in ("full", "ingest"):
            from hengseng.ingestion.orchestrator import ingest_all
            result = ingest_all(db=db, tickers=tickers, days=days, max_workers=3)
            details["ingest"] = result
        if mode in ("full", "analyze"):
            from hengseng.analytics.pipeline import analyze_all
            result = analyze_all(db=db, tickers=tickers)
            details["analyze"] = result
        db.finish_pipeline_run(run_id, "completed", details)
    except Exception as exc:
        db.finish_pipeline_run(run_id, "failed", {"error": str(exc)})


@router.post("/api/pipeline/run")
async def pipeline_run(
    body: PipelineRunRequest,
    background_tasks: BackgroundTasks,
    sync: bool = Query(False),
    db: Database = Depends(get_db),
):
    run_id = db.start_pipeline_run(body.mode)

    if sync:
        _run_pipeline(db, body.mode, body.tickers, body.days, run_id)
        latest = db.get_latest_run()
        return {"run_id": run_id, "status": "completed", "latest_run": latest}

    background_tasks.add_task(_run_pipeline, db, body.mode, body.tickers, body.days, run_id)
    return {"run_id": run_id, "status": "started", "mode": body.mode}
