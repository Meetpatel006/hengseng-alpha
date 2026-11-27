"""Yahoo Finance market data through Firecrawl Alexandria."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from hengseng.config import AssetSpec
from hengseng.schemas import PriceBar

from .firecrawl_client import FirecrawlCLI
from .timestamps import parse_to_utc


def _payload(value: Any) -> Any:
    """Unwrap Firecrawl / Alexandria response envelopes to the inner provider payload."""
    if isinstance(value, dict):
        if "bars" in value or "price" in value or "regularMarketPrice" in value:
            return value
        if "alexandria" in value and isinstance(value["alexandria"], list) and value["alexandria"]:
            first = value["alexandria"][0]
            if isinstance(first, dict):
                return _payload(first.get("data", first))
        for key in ("data", "result", "response"):
            if key in value and isinstance(value[key], (dict, list)):
                return _payload(value[key])
    return value


def _number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _bar_time(value: Any) -> datetime:
    if isinstance(value, (int, float)):
        timestamp = float(value) / (1000.0 if float(value) > 10_000_000_000 else 1.0)
        return datetime.fromtimestamp(timestamp, timezone.utc)
    return parse_to_utc(value, "UTC")


def parse_alexandria_bars(payload: Any, asset: AssetSpec, interval: str) -> list[PriceBar]:
    value = _payload(payload)
    if isinstance(value, dict):
        bars = value.get("bars") or value.get("candles") or value.get("prices") or []
    else:
        bars = value if isinstance(value, list) else []
    output: list[PriceBar] = []
    for raw in bars:
        if not isinstance(raw, dict):
            continue
        timestamp = (
            raw.get("datetime")
            or raw.get("timestamp_ms")
            or raw.get("timestamp")
            or raw.get("time")
            or raw.get("date")
        )
        if timestamp is None:
            continue
        close = raw.get("close", raw.get("adjclose", raw.get("adj_close")))
        if close is None:
            continue
        close_f = _number(close)
        output.append(
            PriceBar(
                ticker=asset.ticker,
                exchange=asset.exchange,
                interval=interval,
                timestamp_utc=_bar_time(timestamp),
                open=_number(raw.get("open"), close_f),
                high=_number(raw.get("high"), close_f),
                low=_number(raw.get("low"), close_f),
                close=close_f,
                volume=_number(raw.get("volume")),
                adj_close=_number(raw.get("adj_close", raw.get("adjclose")), close_f),
            )
        )
    return output


def _quote_bar(payload: Any, asset: AssetSpec) -> list[PriceBar]:
    value = _payload(payload)
    if isinstance(value, dict):
        quote = value.get("quote", value)
        price = quote.get("price", quote.get("regularMarketPrice", quote.get("regular_market_price", quote.get("close"))))
        timestamp = quote.get("price_time_ms", quote.get("market_time_ms", quote.get("regularMarketTime", quote.get("timestamp"))))
        if price is not None and timestamp is not None:
            price_f = _number(price)
            return [
                PriceBar(
                    ticker=asset.ticker,
                    exchange=asset.exchange,
                    interval="1d",
                    timestamp_utc=_bar_time(timestamp),
                    open=_number(quote.get("open"), price_f),
                    high=_number(quote.get("day_high"), price_f),
                    low=_number(quote.get("day_low"), price_f),
                    close=price_f,
                    volume=_number(quote.get("volume")),
                    adj_close=price_f,
                )
            ]
    return []


def fetch_price_bars(client: FirecrawlCLI, asset: AssetSpec, interval: str) -> list[PriceBar]:
    options = {
        "symbol": asset.ticker,
        "range": "6mo" if interval == "1d" else "3mo",
        "interval": interval,
    }
    try:
        bars = parse_alexandria_bars(
            client.alexandria("finance-yahoo-com/equities/history", options),
            asset,
            interval,
        )
        if bars:
            return bars
        if interval == "1d":
            return _quote_bar(
                client.alexandria("finance-yahoo-com/equities/quote", {"symbol": asset.ticker}),
                asset,
            )
    except Exception:
        return []
    return []


def ingest_market_data(client: FirecrawlCLI, asset: AssetSpec) -> list[PriceBar]:
    bars: list[PriceBar] = []
    for interval in ("1d", "60m"):
        bars.extend(fetch_price_bars(client, asset, interval))
    return bars
