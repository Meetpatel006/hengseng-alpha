"""Purged walk-forward out-of-sample validation and n+1 price prediction."""

from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
from scipy.stats import spearmanr
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from hengseng.config import AssetSpec
from hengseng.schemas import (
    NewsArticle,
    PriceBar,
    SocialPost,
    TickerSignal,
    ValidationFoldPoint,
    ValidationSummary,
)

from .features import ALL_FEATURES, TECHNICAL_FEATURES, build_feature_dataframe
from .sentiment import aggregate_sentiment
from .technicals import compute_technicals, extract_support_resistance

MODEL_NAME = "Ridge+HistGradientBoosting"


def _fit_predict_ensemble(X_train, y_train, X_test) -> float:
    ridge = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=2.0))
    ridge.fit(X_train, y_train)
    pred_ridge = float(ridge.predict(X_test)[0])

    imputer = SimpleImputer(strategy="median")
    X_tr_imp = imputer.fit_transform(X_train)
    X_te_imp = imputer.transform(X_test)
    hgbr = HistGradientBoostingRegressor(
        max_iter=40,
        max_leaf_nodes=6,
        min_samples_leaf=5,
        learning_rate=0.08,
        random_state=42,
    )
    hgbr.fit(X_tr_imp, y_train)
    pred_hgbr = float(hgbr.predict(X_te_imp)[0])

    return 0.6 * pred_ridge + 0.4 * pred_hgbr


def _compute_feature_importances(X_train, y_train) -> dict[str, float]:
    """Compute normalized feature importance from standardized Ridge + tree split sensitivity."""
    if len(y_train) < 5:
        uniform = round(1.0 / len(ALL_FEATURES), 4)
        return {col: uniform for col in ALL_FEATURES}

    ridge = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=2.0))
    ridge.fit(X_train, y_train)
    coefs = np.abs(ridge.named_steps["ridge"].coef_)
    total = float(np.sum(coefs))
    if total <= 1e-12:
        uniform = round(1.0 / len(ALL_FEATURES), 4)
        return {col: uniform for col in ALL_FEATURES}
    norm = coefs / total
    return {col: round(float(val), 4) for col, val in zip(ALL_FEATURES, norm)}


def train_and_predict_ticker(
    asset: AssetSpec,
    bars_1d: list[PriceBar],
    bars_60m: list[PriceBar],
    posts: list[SocialPost],
    news: list[NewsArticle],
) -> tuple[TickerSignal, ValidationSummary, list[ValidationFoldPoint]]:
    """Run purged walk-forward OOS validation and produce the n+1 forecast."""
    bars = sorted(bars_1d if len(bars_1d) >= 35 else bars_60m, key=lambda b: b.timestamp_utc)
    if not bars:
        raise ValueError(f"No price bars available for {asset.ticker}")

    full_df = build_feature_dataframe(bars, posts, news)
    labeled_df = full_df.dropna(subset=["target_ret"]).reset_index(drop=True)

    X_all_labeled = labeled_df[ALL_FEATURES].replace([np.inf, -np.inf], np.nan)
    X_tech_labeled = labeled_df[TECHNICAL_FEATURES].replace([np.inf, -np.inf], np.nan)
    y_labeled = labeled_df["target_ret"].to_numpy(dtype=float)

    # Purged expanding walk-forward validation (1-bar purge gap between train_end and i)
    points: list[ValidationFoldPoint] = []
    oos_residuals: list[float] = []
    start_idx = max(18, int(len(labeled_df) * 0.55))

    for i in range(start_idx, len(labeled_df)):
        train_end = i - 1  # 1-bar purge gap
        if train_end < 12:
            continue

        pred_ret = _fit_predict_ensemble(
            X_all_labeled.iloc[:train_end],
            y_labeled[:train_end],
            X_all_labeled.iloc[[i]],
        )

        tech_model = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=2.0))
        tech_model.fit(X_tech_labeled.iloc[:train_end], y_labeled[:train_end])
        tech_pred_ret = float(tech_model.predict(X_tech_labeled.iloc[[i]])[0])

        curr_bar = bars[i]
        actual_next_bar = bars[i + 1]
        actual_ret = float(y_labeled[i])
        oos_residuals.append(actual_ret - pred_ret)

        points.append(
            ValidationFoldPoint(
                ticker=asset.ticker,
                exchange=asset.exchange,
                interval=curr_bar.interval,
                target_timestamp_utc=actual_next_bar.timestamp_utc,
                actual_close=round(actual_next_bar.close, 4),
                predicted_close=round(float(curr_bar.close * np.exp(pred_ret)), 4),
                baseline_naive_close=round(curr_bar.close, 4),
                technical_only_close=round(float(curr_bar.close * np.exp(tech_pred_ret)), 4),
                actual_return_pct=round((actual_next_bar.close / curr_bar.close - 1.0) * 100.0, 4),
                predicted_return_pct=round((float(np.exp(pred_ret)) - 1.0) * 100.0, 4),
                model_name=MODEL_NAME,
            )
        )

    if points:
        err = np.array([p.predicted_close - p.actual_close for p in points], dtype=float)
        terr = np.array([p.technical_only_close - p.actual_close for p in points], dtype=float)
        naive_err = np.array([p.baseline_naive_close - p.actual_close for p in points], dtype=float)
        actuals = np.array([p.actual_close for p in points], dtype=float)
        act_ret = np.array([p.actual_return_pct for p in points], dtype=float)
        pred_ret_arr = np.array([p.predicted_return_pct for p in points], dtype=float)

        model_rmse = float(np.sqrt(np.mean(err ** 2)))
        model_mae = float(np.mean(np.abs(err)))
        model_mape = float(np.mean(np.abs(err) / np.maximum(actuals, 1e-6)) * 100.0)
        dir_acc = float(np.mean(np.sign(pred_ret_arr) == np.sign(act_ret)) * 100.0)
        tech_rmse = float(np.sqrt(np.mean(terr ** 2)))
        tech_dir_acc = float(
            np.mean(
                [
                    np.sign(p.technical_only_close - p.baseline_naive_close)
                    == np.sign(p.actual_return_pct)
                    for p in points
                ]
            )
            * 100.0
        )
        naive_rmse = float(np.sqrt(np.mean(naive_err ** 2)))
        ic_raw = spearmanr(pred_ret_arr, act_ret).statistic if len(points) > 2 else 0.0
        spearman_ic = 0.0 if np.isnan(ic_raw) else float(ic_raw)

        strat_rets = np.sign(pred_ret_arr) * act_ret
        strat_std = float(np.std(strat_rets))
        ann_factor = np.sqrt(252.0 if bars[0].interval == "1d" else 252.0 * 6.5)
        sharpe = float((np.mean(strat_rets) / strat_std) * ann_factor) if strat_std > 1e-9 else 0.0
        lift_pct = float(((tech_rmse - model_rmse) / max(tech_rmse, 1e-9)) * 100.0)
    else:
        model_rmse = model_mae = model_mape = dir_acc = tech_rmse = tech_dir_acc = naive_rmse = 0.0
        spearman_ic = sharpe = lift_pct = 0.0

    importances = _compute_feature_importances(X_all_labeled, y_labeled)

    summary = ValidationSummary(
        ticker=asset.ticker,
        exchange=asset.exchange,
        n_samples=len(points),
        model_rmse=round(model_rmse, 4),
        model_mae=round(model_mae, 4),
        model_mape_pct=round(model_mape, 4),
        directional_accuracy_pct=round(dir_acc, 2),
        spearman_ic=round(spearman_ic, 4),
        strategy_sharpe=round(sharpe, 3),
        technical_only_rmse=round(tech_rmse, 4),
        technical_only_dir_acc_pct=round(tech_dir_acc, 2),
        naive_rmse=round(naive_rmse, 4),
        sentiment_lift_rmse_pct=round(lift_pct, 2),
        feature_importances=importances,
    )

    # Final n -> n+1 prediction using the latest bar row (bar n, whose target_ret is NaN)
    latest_X = full_df[ALL_FEATURES].replace([np.inf, -np.inf], np.nan).iloc[[-1]]
    if len(y_labeled) >= 8:
        next_ret = _fit_predict_ensemble(X_all_labeled, y_labeled, latest_X)
    else:
        next_ret = 0.0

    # Empirical 80% CI from OOS residuals (or fallback to 1.28 * recent return std)
    if len(oos_residuals) >= 5:
        q_low, q_high = np.quantile(oos_residuals, [0.10, 0.90])
    else:
        vol = float(np.std(y_labeled)) if len(y_labeled) > 1 else 0.015
        q_low, q_high = -1.28 * vol, 1.28 * vol

    last_bar = bars[-1]
    prev_close = bars[-2].close if len(bars) >= 2 else last_bar.close
    pred_price = float(last_bar.close * np.exp(next_ret))
    ci_low = float(last_bar.close * np.exp(next_ret + float(q_low)))
    ci_high = float(last_bar.close * np.exp(next_ret + float(q_high)))
    if ci_low > pred_price:
        ci_low = pred_price * 0.985
    if ci_high < pred_price:
        ci_high = pred_price * 1.015

    tech_now = compute_technicals(bars)
    agg = aggregate_sentiment(posts, news)

    # Combine model prediction & composite sentiment into directional stance
    blended_signal = next_ret + 0.002 * agg["composite_sentiment"]
    if blended_signal > 0.001:
        direction = "BULLISH"
        position = "LONG"
    elif blended_signal < -0.001:
        direction = "BEARISH"
        position = "SHORT"
    else:
        direction = "NEUTRAL"
        position = "HOLD"

    atr_pct = (float(tech_now["atr_14"]) / max(last_bar.close, 1e-9)) or 0.02
    raw_size = (abs(blended_signal) / max(atr_pct, 0.005)) * 45.0
    position_size = 0.0 if position == "HOLD" else float(np.clip(raw_size, 10.0, 100.0))

    sources_used = sorted({p.source for p in posts})

    signal = TickerSignal(
        ticker=asset.ticker,
        exchange=asset.exchange,
        asset_name=asset.name_en,
        asset_name_local=asset.name_local,
        sector=asset.sector,
        currency=asset.currency,
        current_price=round(last_bar.close, 2),
        previous_close=round(prev_close, 2),
        price_change_pct=round((last_bar.close / max(prev_close, 1e-9) - 1.0) * 100.0, 2),
        social_mentions=len(posts),
        news_mentions=len(news),
        sources_used=sources_used,
        social_sentiment=agg["social_sentiment"],
        news_sentiment=agg["news_sentiment"],
        composite_sentiment=agg["composite_sentiment"],
        engagement_weighted_sentiment=agg["engagement_weighted_sentiment"],
        retail_news_divergence=agg["retail_news_divergence"],
        mention_velocity_z=agg["mention_velocity_z"],
        direction=direction,
        position=position,
        position_size_pct=round(position_size, 1),
        support_resistance=extract_support_resistance(bars, last_bar.close),
        rsi_14=float(tech_now["rsi_14"]),
        atr_14=float(tech_now["atr_14"]),
        ema_trend=str(tech_now["ema_trend"]),
        predicted_next_price=round(pred_price, 2),
        predicted_return_pct=round((float(np.exp(next_ret)) - 1.0) * 100.0, 3),
        prediction_ci_low=round(ci_low, 2),
        prediction_ci_high=round(ci_high, 2),
        model_name=MODEL_NAME,
        oos_directional_accuracy=summary.directional_accuracy_pct,
        oos_rmse=summary.model_rmse,
        oos_mae=summary.model_mae,
        updated_at_utc=datetime.now(timezone.utc),
    )

    return signal, summary, points
