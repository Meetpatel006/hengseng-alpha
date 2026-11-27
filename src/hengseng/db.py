"""SQLite persistence layer for market bars, social posts, news, signals, and OOS validation."""

from __future__ import annotations

import gzip
import json
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

from hengseng.config import ASSET_UNIVERSE, settings
from hengseng.schemas import (
    NewsArticle,
    PriceBar,
    SocialPost,
    SupportResistance,
    TickerSignal,
    ValidationFoldPoint,
    ValidationSummary,
)

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS assets (
    ticker TEXT PRIMARY KEY,
    exchange TEXT NOT NULL,
    code TEXT NOT NULL,
    name_en TEXT NOT NULL,
    name_local TEXT NOT NULL,
    currency TEXT NOT NULL,
    sector TEXT NOT NULL,
    cashtags_json TEXT NOT NULL,
    keywords_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS price_bars (
    ticker TEXT NOT NULL,
    exchange TEXT NOT NULL,
    interval TEXT NOT NULL,
    timestamp_utc TEXT NOT NULL,
    open REAL NOT NULL,
    high REAL NOT NULL,
    low REAL NOT NULL,
    close REAL NOT NULL,
    volume REAL NOT NULL,
    adj_close REAL,
    PRIMARY KEY (ticker, interval, timestamp_utc)
);

CREATE INDEX IF NOT EXISTS idx_price_bars_lookup
ON price_bars (ticker, interval, timestamp_utc DESC);

CREATE TABLE IF NOT EXISTS social_posts (
    post_id TEXT PRIMARY KEY,
    ticker TEXT NOT NULL,
    exchange TEXT NOT NULL,
    source TEXT NOT NULL,
    timestamp_utc TEXT NOT NULL,
    author TEXT NOT NULL,
    author_followers INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL,
    likes INTEGER NOT NULL DEFAULT 0,
    reposts INTEGER NOT NULL DEFAULT 0,
    views INTEGER NOT NULL DEFAULT 0,
    query_matched TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'auto',
    sentiment_score REAL
);

CREATE INDEX IF NOT EXISTS idx_social_posts_ticker_time
ON social_posts (ticker, timestamp_utc DESC);

CREATE TABLE IF NOT EXISTS news_articles (
    article_id TEXT PRIMARY KEY,
    ticker TEXT NOT NULL,
    exchange TEXT NOT NULL,
    source_domain TEXT NOT NULL DEFAULT '',
    published_utc TEXT NOT NULL,
    title TEXT NOT NULL,
    snippet TEXT NOT NULL DEFAULT '',
    full_text TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL,
    sentiment_score REAL
);

CREATE INDEX IF NOT EXISTS idx_news_articles_ticker_time
ON news_articles (ticker, published_utc DESC);

CREATE TABLE IF NOT EXISTS ticker_signals (
    ticker TEXT PRIMARY KEY,
    exchange TEXT NOT NULL,
    asset_name TEXT NOT NULL,
    asset_name_local TEXT NOT NULL,
    sector TEXT NOT NULL,
    currency TEXT NOT NULL,
    current_price REAL NOT NULL,
    previous_close REAL NOT NULL,
    price_change_pct REAL NOT NULL,
    social_mentions INTEGER NOT NULL,
    news_mentions INTEGER NOT NULL,
    sources_used_json TEXT NOT NULL,
    social_sentiment REAL NOT NULL,
    news_sentiment REAL NOT NULL,
    composite_sentiment REAL NOT NULL,
    engagement_weighted_sentiment REAL NOT NULL,
    retail_news_divergence REAL NOT NULL,
    mention_velocity_z REAL NOT NULL,
    direction TEXT NOT NULL,
    position TEXT NOT NULL,
    position_size_pct REAL NOT NULL,
    support_resistance_json TEXT NOT NULL,
    rsi_14 REAL,
    atr_14 REAL,
    ema_trend TEXT NOT NULL,
    predicted_next_price REAL NOT NULL,
    predicted_return_pct REAL NOT NULL,
    prediction_ci_low REAL NOT NULL,
    prediction_ci_high REAL NOT NULL,
    model_name TEXT NOT NULL,
    oos_directional_accuracy REAL,
    oos_rmse REAL,
    oos_mae REAL,
    updated_at_utc TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS validation_points (
    ticker TEXT NOT NULL,
    exchange TEXT NOT NULL,
    interval TEXT NOT NULL,
    target_timestamp_utc TEXT NOT NULL,
    actual_close REAL NOT NULL,
    predicted_close REAL NOT NULL,
    baseline_naive_close REAL NOT NULL,
    technical_only_close REAL NOT NULL,
    actual_return_pct REAL NOT NULL,
    predicted_return_pct REAL NOT NULL,
    model_name TEXT NOT NULL,
    PRIMARY KEY (ticker, interval, target_timestamp_utc)
);

CREATE TABLE IF NOT EXISTS validation_summaries (
    ticker TEXT PRIMARY KEY,
    exchange TEXT NOT NULL,
    n_samples INTEGER NOT NULL,
    model_rmse REAL NOT NULL,
    model_mae REAL NOT NULL,
    model_mape_pct REAL NOT NULL,
    directional_accuracy_pct REAL NOT NULL,
    spearman_ic REAL NOT NULL,
    strategy_sharpe REAL NOT NULL,
    technical_only_rmse REAL NOT NULL,
    technical_only_dir_acc_pct REAL NOT NULL,
    naive_rmse REAL NOT NULL,
    sentiment_lift_rmse_pct REAL NOT NULL,
    feature_importances_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at_utc TEXT NOT NULL,
    finished_at_utc TEXT,
    status TEXT NOT NULL,
    mode TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}'
);
"""


def _iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _parse_iso(val: str) -> datetime:
    dt = datetime.fromisoformat(val)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class Database:
    """Thread-safe lightweight SQLite repository."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self._explicit_path = db_path is not None
        self.db_path = db_path or settings.resolved_db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _maybe_hydrate_seed(self) -> None:
        """Populate default runtime DB from bundled snapshot when running in fresh cloud containers."""
        if self._explicit_path:
            return
        seed_gz = Path(__file__).resolve().parent / "seed_snapshot.db.gz"
        if not seed_gz.exists():
            return
        needs_seed = not self.db_path.exists()
        if not needs_seed:
            try:
                with self.connect() as conn:
                    row = conn.execute("SELECT COUNT(*) FROM ticker_signals").fetchone()
                    needs_seed = row is not None and int(row[0]) == 0
            except sqlite3.Error:
                needs_seed = True
        if needs_seed:
            tmp_target = self.db_path.with_suffix(".db.tmp")
            with gzip.open(seed_gz, "rb") as src, open(tmp_target, "wb") as dst:
                shutil.copyfileobj(src, dst)
            tmp_target.replace(self.db_path)

    def init_db(self) -> None:
        self._maybe_hydrate_seed()
        with self.connect() as conn:
            conn.executescript(SCHEMA_SQL)
            for asset in ASSET_UNIVERSE:
                conn.execute(
                    """
                    INSERT INTO assets (
                        ticker, exchange, code, name_en, name_local, currency,
                        sector, cashtags_json, keywords_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(ticker) DO UPDATE SET
                        exchange=excluded.exchange,
                        code=excluded.code,
                        name_en=excluded.name_en,
                        name_local=excluded.name_local,
                        currency=excluded.currency,
                        sector=excluded.sector,
                        cashtags_json=excluded.cashtags_json,
                        keywords_json=excluded.keywords_json
                    """,
                    (
                        asset.ticker,
                        asset.exchange,
                        asset.code,
                        asset.name_en,
                        asset.name_local,
                        asset.currency,
                        asset.sector,
                        json.dumps(list(asset.cashtags)),
                        json.dumps(list(asset.keywords), ensure_ascii=False),
                    ),
                )

    def upsert_price_bars(self, bars: list[PriceBar]) -> int:
        if not bars:
            return 0
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO price_bars (
                    ticker, exchange, interval, timestamp_utc,
                    open, high, low, close, volume, adj_close
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker, interval, timestamp_utc) DO UPDATE SET
                    open=excluded.open,
                    high=excluded.high,
                    low=excluded.low,
                    close=excluded.close,
                    volume=excluded.volume,
                    adj_close=excluded.adj_close
                """,
                [
                    (
                        b.ticker,
                        b.exchange,
                        b.interval,
                        _iso_utc(b.timestamp_utc),
                        b.open,
                        b.high,
                        b.low,
                        b.close,
                        b.volume,
                        b.adj_close,
                    )
                    for b in bars
                ],
            )
        return len(bars)

    def get_price_bars(self, ticker: str, interval: str = "1d", limit: int = 500) -> list[PriceBar]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM price_bars
                WHERE ticker = ? AND interval = ?
                ORDER BY timestamp_utc ASC
                LIMIT ?
                """,
                (ticker, interval, limit),
            ).fetchall()
        return [
            PriceBar(
                ticker=r["ticker"],
                exchange=r["exchange"],
                interval=r["interval"],
                timestamp_utc=_parse_iso(r["timestamp_utc"]),
                open=r["open"],
                high=r["high"],
                low=r["low"],
                close=r["close"],
                volume=r["volume"],
                adj_close=r["adj_close"],
            )
            for r in rows
        ]

    def upsert_social_posts(self, posts: list[SocialPost]) -> int:
        if not posts:
            return 0
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO social_posts (
                    post_id, ticker, exchange, source, timestamp_utc,
                    author, author_followers, title, text,
                    likes, reposts, views, query_matched, url, language, sentiment_score
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(post_id) DO UPDATE SET
                    likes=excluded.likes,
                    reposts=excluded.reposts,
                    views=excluded.views,
                    sentiment_score=COALESCE(excluded.sentiment_score, social_posts.sentiment_score)
                """,
                [
                    (
                        p.post_id,
                        p.ticker,
                        p.exchange,
                        p.source,
                        _iso_utc(p.timestamp_utc),
                        p.author,
                        p.author_followers,
                        p.title,
                        p.text,
                        p.likes,
                        p.reposts,
                        p.views,
                        p.query_matched,
                        p.url,
                        p.language,
                        p.sentiment_score,
                    )
                    for p in posts
                ],
            )
        return len(posts)

    def get_social_posts(
        self,
        ticker: Optional[str] = None,
        exchange: Optional[str] = None,
        source: Optional[str] = None,
        limit: int = 200,
    ) -> list[SocialPost]:
        clauses: list[str] = []
        params: list[object] = []
        if ticker:
            clauses.append("ticker = ?")
            params.append(ticker)
        if exchange:
            clauses.append("exchange = ?")
            params.append(exchange)
        if source:
            clauses.append("source = ?")
            params.append(source)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM social_posts
                {where}
                ORDER BY timestamp_utc DESC
                LIMIT ?
                """,
                tuple(params),
            ).fetchall()
        return [
            SocialPost(
                post_id=r["post_id"],
                ticker=r["ticker"],
                exchange=r["exchange"],
                source=r["source"],
                timestamp_utc=_parse_iso(r["timestamp_utc"]),
                author=r["author"],
                author_followers=r["author_followers"],
                title=r["title"],
                text=r["text"],
                likes=r["likes"],
                reposts=r["reposts"],
                views=r["views"],
                query_matched=r["query_matched"],
                url=r["url"],
                language=r["language"],
                sentiment_score=r["sentiment_score"],
            )
            for r in rows
        ]

    def upsert_news_articles(self, articles: list[NewsArticle]) -> int:
        if not articles:
            return 0
        with self.connect() as conn:
            conn.executemany(
                """
                INSERT INTO news_articles (
                    article_id, ticker, exchange, source_domain,
                    published_utc, title, snippet, full_text, url, sentiment_score
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(article_id) DO UPDATE SET
                    snippet=excluded.snippet,
                    full_text=CASE WHEN length(excluded.full_text) > length(news_articles.full_text)
                                   THEN excluded.full_text ELSE news_articles.full_text END,
                    sentiment_score=COALESCE(excluded.sentiment_score, news_articles.sentiment_score)
                """,
                [
                    (
                        a.article_id,
                        a.ticker,
                        a.exchange,
                        a.source_domain,
                        _iso_utc(a.published_utc),
                        a.title,
                        a.snippet,
                        a.full_text,
                        a.url,
                        a.sentiment_score,
                    )
                    for a in articles
                ],
            )
        return len(articles)

    def get_news_articles(
        self,
        ticker: Optional[str] = None,
        exchange: Optional[str] = None,
        limit: int = 100,
    ) -> list[NewsArticle]:
        clauses: list[str] = []
        params: list[object] = []
        if ticker:
            clauses.append("ticker = ?")
            params.append(ticker)
        if exchange:
            clauses.append("exchange = ?")
            params.append(exchange)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM news_articles
                {where}
                ORDER BY published_utc DESC
                LIMIT ?
                """,
                tuple(params),
            ).fetchall()
        return [
            NewsArticle(
                article_id=r["article_id"],
                ticker=r["ticker"],
                exchange=r["exchange"],
                source_domain=r["source_domain"],
                published_utc=_parse_iso(r["published_utc"]),
                title=r["title"],
                snippet=r["snippet"],
                full_text=r["full_text"],
                url=r["url"],
                sentiment_score=r["sentiment_score"],
            )
            for r in rows
        ]

    def upsert_ticker_signal(self, signal: TickerSignal) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO ticker_signals (
                    ticker, exchange, asset_name, asset_name_local, sector, currency,
                    current_price, previous_close, price_change_pct,
                    social_mentions, news_mentions, sources_used_json,
                    social_sentiment, news_sentiment, composite_sentiment,
                    engagement_weighted_sentiment, retail_news_divergence, mention_velocity_z,
                    direction, position, position_size_pct,
                    support_resistance_json, rsi_14, atr_14, ema_trend,
                    predicted_next_price, predicted_return_pct,
                    prediction_ci_low, prediction_ci_high, model_name,
                    oos_directional_accuracy, oos_rmse, oos_mae, updated_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    current_price=excluded.current_price,
                    previous_close=excluded.previous_close,
                    price_change_pct=excluded.price_change_pct,
                    social_mentions=excluded.social_mentions,
                    news_mentions=excluded.news_mentions,
                    sources_used_json=excluded.sources_used_json,
                    social_sentiment=excluded.social_sentiment,
                    news_sentiment=excluded.news_sentiment,
                    composite_sentiment=excluded.composite_sentiment,
                    engagement_weighted_sentiment=excluded.engagement_weighted_sentiment,
                    retail_news_divergence=excluded.retail_news_divergence,
                    mention_velocity_z=excluded.mention_velocity_z,
                    direction=excluded.direction,
                    position=excluded.position,
                    position_size_pct=excluded.position_size_pct,
                    support_resistance_json=excluded.support_resistance_json,
                    rsi_14=excluded.rsi_14,
                    atr_14=excluded.atr_14,
                    ema_trend=excluded.ema_trend,
                    predicted_next_price=excluded.predicted_next_price,
                    predicted_return_pct=excluded.predicted_return_pct,
                    prediction_ci_low=excluded.prediction_ci_low,
                    prediction_ci_high=excluded.prediction_ci_high,
                    model_name=excluded.model_name,
                    oos_directional_accuracy=excluded.oos_directional_accuracy,
                    oos_rmse=excluded.oos_rmse,
                    oos_mae=excluded.oos_mae,
                    updated_at_utc=excluded.updated_at_utc
                """,
                (
                    signal.ticker,
                    signal.exchange,
                    signal.asset_name,
                    signal.asset_name_local,
                    signal.sector,
                    signal.currency,
                    signal.current_price,
                    signal.previous_close,
                    signal.price_change_pct,
                    signal.social_mentions,
                    signal.news_mentions,
                    json.dumps(signal.sources_used),
                    signal.social_sentiment,
                    signal.news_sentiment,
                    signal.composite_sentiment,
                    signal.engagement_weighted_sentiment,
                    signal.retail_news_divergence,
                    signal.mention_velocity_z,
                    signal.direction,
                    signal.position,
                    signal.position_size_pct,
                    signal.support_resistance.model_dump_json(),
                    signal.rsi_14,
                    signal.atr_14,
                    signal.ema_trend,
                    signal.predicted_next_price,
                    signal.predicted_return_pct,
                    signal.prediction_ci_low,
                    signal.prediction_ci_high,
                    signal.model_name,
                    signal.oos_directional_accuracy,
                    signal.oos_rmse,
                    signal.oos_mae,
                    _iso_utc(signal.updated_at_utc),
                ),
            )

    def get_ticker_signals(self, exchange: Optional[str] = None) -> list[TickerSignal]:
        where = "WHERE exchange = ?" if exchange else ""
        params: tuple[object, ...] = (exchange,) if exchange else ()
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM ticker_signals {where} ORDER BY social_mentions DESC, composite_sentiment DESC",
                params,
            ).fetchall()
        return [self._row_to_signal(r) for r in rows]

    def get_ticker_signal(self, ticker: str) -> Optional[TickerSignal]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM ticker_signals WHERE ticker = ?", (ticker,)).fetchone()
        return self._row_to_signal(row) if row else None

    @staticmethod
    def _row_to_signal(r: sqlite3.Row) -> TickerSignal:
        return TickerSignal(
            ticker=r["ticker"],
            exchange=r["exchange"],
            asset_name=r["asset_name"],
            asset_name_local=r["asset_name_local"],
            sector=r["sector"],
            currency=r["currency"],
            current_price=r["current_price"],
            previous_close=r["previous_close"],
            price_change_pct=r["price_change_pct"],
            social_mentions=r["social_mentions"],
            news_mentions=r["news_mentions"],
            sources_used=json.loads(r["sources_used_json"]),
            social_sentiment=r["social_sentiment"],
            news_sentiment=r["news_sentiment"],
            composite_sentiment=r["composite_sentiment"],
            engagement_weighted_sentiment=r["engagement_weighted_sentiment"],
            retail_news_divergence=r["retail_news_divergence"],
            mention_velocity_z=r["mention_velocity_z"],
            direction=r["direction"],
            position=r["position"],
            position_size_pct=r["position_size_pct"],
            support_resistance=SupportResistance.model_validate_json(r["support_resistance_json"]),
            rsi_14=r["rsi_14"],
            atr_14=r["atr_14"],
            ema_trend=r["ema_trend"],
            predicted_next_price=r["predicted_next_price"],
            predicted_return_pct=r["predicted_return_pct"],
            prediction_ci_low=r["prediction_ci_low"],
            prediction_ci_high=r["prediction_ci_high"],
            model_name=r["model_name"],
            oos_directional_accuracy=r["oos_directional_accuracy"],
            oos_rmse=r["oos_rmse"],
            oos_mae=r["oos_mae"],
            updated_at_utc=_parse_iso(r["updated_at_utc"]),
        )

    def replace_validation(
        self,
        ticker: str,
        summary: ValidationSummary,
        points: list[ValidationFoldPoint],
    ) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM validation_points WHERE ticker = ?", (ticker,))
            if points:
                conn.executemany(
                    """
                    INSERT INTO validation_points (
                        ticker, exchange, interval, target_timestamp_utc,
                        actual_close, predicted_close, baseline_naive_close,
                        technical_only_close, actual_return_pct, predicted_return_pct, model_name
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        (
                            p.ticker,
                            p.exchange,
                            p.interval,
                            _iso_utc(p.target_timestamp_utc),
                            p.actual_close,
                            p.predicted_close,
                            p.baseline_naive_close,
                            p.technical_only_close,
                            p.actual_return_pct,
                            p.predicted_return_pct,
                            p.model_name,
                        )
                        for p in points
                    ],
                )
            conn.execute(
                """
                INSERT INTO validation_summaries (
                    ticker, exchange, n_samples, model_rmse, model_mae, model_mape_pct,
                    directional_accuracy_pct, spearman_ic, strategy_sharpe,
                    technical_only_rmse, technical_only_dir_acc_pct, naive_rmse,
                    sentiment_lift_rmse_pct, feature_importances_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(ticker) DO UPDATE SET
                    n_samples=excluded.n_samples,
                    model_rmse=excluded.model_rmse,
                    model_mae=excluded.model_mae,
                    model_mape_pct=excluded.model_mape_pct,
                    directional_accuracy_pct=excluded.directional_accuracy_pct,
                    spearman_ic=excluded.spearman_ic,
                    strategy_sharpe=excluded.strategy_sharpe,
                    technical_only_rmse=excluded.technical_only_rmse,
                    technical_only_dir_acc_pct=excluded.technical_only_dir_acc_pct,
                    naive_rmse=excluded.naive_rmse,
                    sentiment_lift_rmse_pct=excluded.sentiment_lift_rmse_pct,
                    feature_importances_json=excluded.feature_importances_json
                """,
                (
                    summary.ticker,
                    summary.exchange,
                    summary.n_samples,
                    summary.model_rmse,
                    summary.model_mae,
                    summary.model_mape_pct,
                    summary.directional_accuracy_pct,
                    summary.spearman_ic,
                    summary.strategy_sharpe,
                    summary.technical_only_rmse,
                    summary.technical_only_dir_acc_pct,
                    summary.naive_rmse,
                    summary.sentiment_lift_rmse_pct,
                    json.dumps(summary.feature_importances),
                ),
            )

    def get_validation_summaries(self, exchange: Optional[str] = None) -> list[ValidationSummary]:
        where = "WHERE exchange = ?" if exchange else ""
        params: tuple[object, ...] = (exchange,) if exchange else ()
        with self.connect() as conn:
            rows = conn.execute(
                f"SELECT * FROM validation_summaries {where} ORDER BY directional_accuracy_pct DESC",
                params,
            ).fetchall()
        return [
            ValidationSummary(
                ticker=r["ticker"],
                exchange=r["exchange"],
                n_samples=r["n_samples"],
                model_rmse=r["model_rmse"],
                model_mae=r["model_mae"],
                model_mape_pct=r["model_mape_pct"],
                directional_accuracy_pct=r["directional_accuracy_pct"],
                spearman_ic=r["spearman_ic"],
                strategy_sharpe=r["strategy_sharpe"],
                technical_only_rmse=r["technical_only_rmse"],
                technical_only_dir_acc_pct=r["technical_only_dir_acc_pct"],
                naive_rmse=r["naive_rmse"],
                sentiment_lift_rmse_pct=r["sentiment_lift_rmse_pct"],
                feature_importances=json.loads(r["feature_importances_json"]),
            )
            for r in rows
        ]

    def get_validation_points(self, ticker: str) -> list[ValidationFoldPoint]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM validation_points
                WHERE ticker = ?
                ORDER BY target_timestamp_utc ASC
                """,
                (ticker,),
            ).fetchall()
        return [
            ValidationFoldPoint(
                ticker=r["ticker"],
                exchange=r["exchange"],
                interval=r["interval"],
                target_timestamp_utc=_parse_iso(r["target_timestamp_utc"]),
                actual_close=r["actual_close"],
                predicted_close=r["predicted_close"],
                baseline_naive_close=r["baseline_naive_close"],
                technical_only_close=r["technical_only_close"],
                actual_return_pct=r["actual_return_pct"],
                predicted_return_pct=r["predicted_return_pct"],
                model_name=r["model_name"],
            )
            for r in rows
        ]

    def start_pipeline_run(self, mode: str) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                "INSERT INTO pipeline_runs (started_at_utc, status, mode) VALUES (?, 'running', ?)",
                (_iso_utc(datetime.now(timezone.utc)), mode),
            )
            return int(cur.lastrowid)

    def finish_pipeline_run(self, run_id: int, status: str, details: dict) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE pipeline_runs
                SET finished_at_utc = ?, status = ?, details_json = ?
                WHERE run_id = ?
                """,
                (
                    _iso_utc(datetime.now(timezone.utc)),
                    status,
                    json.dumps(details),
                    run_id,
                ),
            )

    def get_latest_run(self) -> Optional[dict]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM pipeline_runs ORDER BY run_id DESC LIMIT 1"
            ).fetchone()
        if not row:
            return None
        return {
            "run_id": row["run_id"],
            "started_at_utc": row["started_at_utc"],
            "finished_at_utc": row["finished_at_utc"],
            "status": row["status"],
            "mode": row["mode"],
            "details": json.loads(row["details_json"]),
        }
