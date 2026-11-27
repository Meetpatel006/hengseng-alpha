"""Technical indicators and support/resistance level extraction."""

from __future__ import annotations

import numpy as np

from hengseng.schemas import PriceBar, SupportResistance


def _ema(values: np.ndarray, period: int) -> np.ndarray:
    out = np.full(len(values), np.nan, dtype=float)
    if len(values) == 0:
        return out
    alpha = 2.0 / (period + 1.0)
    out[0] = values[0]
    for i in range(1, len(values)):
        out[i] = alpha * values[i] + (1.0 - alpha) * out[i - 1]
    return out


def compute_technicals(bars: list[PriceBar]) -> dict[str, float | str]:
    """Compute RSI(14), ATR(14), EMA(9/21), Bollinger z-score, and volume ratio."""
    if not bars:
        return {
            "rsi_14": 50.0,
            "atr_14": 0.0,
            "ema_9": 0.0,
            "ema_21": 0.0,
            "ema_trend": "NEUTRAL",
            "bb_z": 0.0,
            "vol_ratio": 1.0,
        }

    closes = np.array([b.close for b in bars], dtype=float)
    highs = np.array([b.high for b in bars], dtype=float)
    lows = np.array([b.low for b in bars], dtype=float)
    vols = np.array([b.volume for b in bars], dtype=float)

    diffs = np.diff(closes, prepend=closes[0])
    gains = np.maximum(diffs, 0.0)
    losses = np.maximum(-diffs, 0.0)
    avg_gain = float(np.mean(gains[-14:]))
    avg_loss = float(np.mean(losses[-14:]))
    if avg_loss == 0.0 and avg_gain > 0.0:
        rsi = 100.0
    elif avg_loss == 0.0:
        rsi = 50.0
    else:
        rs = avg_gain / avg_loss
        rsi = 100.0 - (100.0 / (1.0 + rs))

    prev_close = np.r_[closes[0], closes[:-1]]
    tr = np.maximum(
        highs - lows,
        np.maximum(np.abs(highs - prev_close), np.abs(lows - prev_close)),
    )
    atr = float(np.mean(tr[-14:]))

    ema_9 = float(_ema(closes, 9)[-1])
    ema_21 = float(_ema(closes, 21)[-1])
    if ema_9 > ema_21 * 1.001:
        ema_trend = "BULLISH"
    elif ema_9 < ema_21 * 0.999:
        ema_trend = "BEARISH"
    else:
        ema_trend = "NEUTRAL"

    window = closes[-20:]
    std = float(np.std(window))
    bb_z = float((closes[-1] - float(np.mean(window))) / std) if std > 1e-9 else 0.0

    avg_vol = float(np.mean(vols[-20:]))
    vol_ratio = float(vols[-1] / avg_vol) if avg_vol > 1e-9 else 1.0

    return {
        "rsi_14": round(rsi, 2),
        "atr_14": round(atr, 4),
        "ema_9": round(ema_9, 4),
        "ema_21": round(ema_21, 4),
        "ema_trend": ema_trend,
        "bb_z": round(bb_z, 4),
        "vol_ratio": round(vol_ratio, 4),
    }


def extract_support_resistance(bars: list[PriceBar], current_price: float) -> SupportResistance:
    """Extract S1/S2 and R1/R2 combining swing pivot highs/lows, volume clusters, and ATR bands."""
    tech = compute_technicals(bars)
    atr = float(tech["atr_14"]) or (current_price * 0.02)

    recent = bars[-60:] if len(bars) > 60 else bars
    lows = [b.low for b in recent]
    highs = [b.high for b in recent]

    swing_lows = [
        lows[i]
        for i in range(1, len(lows) - 1)
        if lows[i] <= lows[i - 1] and lows[i] <= lows[i + 1] and lows[i] < current_price
    ]
    swing_highs = [
        highs[i]
        for i in range(1, len(highs) - 1)
        if highs[i] >= highs[i - 1] and highs[i] >= highs[i + 1] and highs[i] > current_price
    ]

    # Floor-pivot from prior session
    ref_bar = recent[-2] if len(recent) >= 2 else recent[-1]
    pivot = (ref_bar.high + ref_bar.low + ref_bar.close) / 3.0
    classic_s1 = 2.0 * pivot - ref_bar.high
    classic_r1 = 2.0 * pivot - ref_bar.low
    if classic_s1 < current_price:
        swing_lows.append(classic_s1)
    if classic_r1 > current_price:
        swing_highs.append(classic_r1)

    below = sorted({round(x, 4) for x in swing_lows if x < current_price}, reverse=True)
    above = sorted({round(x, 4) for x in swing_highs if x > current_price})

    s1 = below[0] if len(below) >= 1 else current_price - 0.75 * atr
    s2_candidates = [x for x in below if x < s1 - 0.15 * atr]
    s2 = s2_candidates[0] if s2_candidates else (s1 - atr)

    r1 = above[0] if len(above) >= 1 else current_price + 0.75 * atr
    r2_candidates = [x for x in above if x > r1 + 0.15 * atr]
    r2 = r2_candidates[0] if r2_candidates else (r1 + atr)

    s1 = max(0.01, min(s1, current_price))
    s2 = max(0.01, min(s2, s1))
    r1 = max(current_price, r1)
    r2 = max(r1, r2)

    return SupportResistance(
        support_1=round(s1, 2),
        support_2=round(s2, 2),
        resistance_1=round(r1, 2),
        resistance_2=round(r2, 2),
        pivot_point=round(pivot, 2),
        method="swing_pivot_classic_atr",
    )
