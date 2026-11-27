"""Application configuration and tracked asset universe for HKEX & KRX."""

from __future__ import annotations

from dataclasses import dataclass
import tempfile
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class AssetSpec:
    """Static metadata and search aliases for a tracked equity."""

    ticker: str
    exchange: Literal["HKEX", "KRX"]
    code: str
    name_en: str
    name_local: str
    currency: str
    cashtags: tuple[str, ...]
    keywords: tuple[str, ...]
    sector: str


ASSET_UNIVERSE: tuple[AssetSpec, ...] = (
    # HKEX (Hang Seng) - 5 major liquid equities
    AssetSpec(
        ticker="0700.HK",
        exchange="HKEX",
        code="00700",
        name_en="Tencent Holdings",
        name_local="騰訊控股",
        currency="HKD",
        cashtags=("$0700.HK", "$TCEHY", "0700.HK", "00700"),
        keywords=("Tencent", "騰訊", "0700"),
        sector="Technology & Gaming",
    ),
    AssetSpec(
        ticker="9988.HK",
        exchange="HKEX",
        code="09988",
        name_en="Alibaba Group",
        name_local="阿里巴巴",
        currency="HKD",
        cashtags=("$9988.HK", "$BABA", "9988.HK", "09988"),
        keywords=("Alibaba", "阿里", "9988"),
        sector="E-Commerce & Cloud",
    ),
    AssetSpec(
        ticker="3690.HK",
        exchange="HKEX",
        code="03690",
        name_en="Meituan",
        name_local="美團",
        currency="HKD",
        cashtags=("$3690.HK", "3690.HK", "03690"),
        keywords=("Meituan", "美團", "3690"),
        sector="Local Services",
    ),
    AssetSpec(
        ticker="1810.HK",
        exchange="HKEX",
        code="01810",
        name_en="Xiaomi Corp",
        name_local="小米集團",
        currency="HKD",
        cashtags=("$1810.HK", "1810.HK", "01810"),
        keywords=("Xiaomi", "小米", "1810"),
        sector="Consumer Hardware & EV",
    ),
    AssetSpec(
        ticker="0005.HK",
        exchange="HKEX",
        code="00005",
        name_en="HSBC Holdings",
        name_local="匯豐控股",
        currency="HKD",
        cashtags=("$0005.HK", "$HSBC", "0005.HK", "00005"),
        keywords=("HSBC", "匯豐", "0005"),
        sector="Banking & Financials",
    ),
    # KRX (Korea Exchange) - 5 major liquid equities
    AssetSpec(
        ticker="005930.KS",
        exchange="KRX",
        code="005930",
        name_en="Samsung Electronics",
        name_local="삼성전자",
        currency="KRW",
        cashtags=("$005930", "005930.KS", "005930"),
        keywords=("Samsung Electronics", "삼성전자", "삼전"),
        sector="Semiconductors & Electronics",
    ),
    AssetSpec(
        ticker="000660.KS",
        exchange="KRX",
        code="000660",
        name_en="SK Hynix",
        name_local="SK하이닉스",
        currency="KRW",
        cashtags=("$000660", "000660.KS", "000660"),
        keywords=("SK Hynix", "하이닉스", "SK하이닉스"),
        sector="Semiconductors & HBM",
    ),
    AssetSpec(
        ticker="035420.KS",
        exchange="KRX",
        code="035420",
        name_en="NAVER",
        name_local="네이버",
        currency="KRW",
        cashtags=("$035420", "035420.KS", "035420"),
        keywords=("NAVER", "네이버", "035420"),
        sector="Internet & AI",
    ),
    AssetSpec(
        ticker="035720.KS",
        exchange="KRX",
        code="035720",
        name_en="Kakao",
        name_local="카카오",
        currency="KRW",
        cashtags=("$035720", "035720.KS", "035720"),
        keywords=("Kakao", "카카오", "035720"),
        sector="Internet & Platform",
    ),
    AssetSpec(
        ticker="005380.KS",
        exchange="KRX",
        code="005380",
        name_en="Hyundai Motor",
        name_local="현대차",
        currency="KRW",
        cashtags=("$005380", "005380.KS", "005380"),
        keywords=("Hyundai Motor", "현대차", "현대자동차"),
        sector="Automotive & Mobility",
    ),
)

ASSET_BY_TICKER: dict[str, AssetSpec] = {a.ticker: a for a in ASSET_UNIVERSE}

EXCHANGE_SOURCES: dict[str, tuple[str, ...]] = {
    "HKEX": ("lihkg", "aastocks_etnet", "futu_moomoo", "telegram"),
    "KRX": ("naver_finance", "daum_finance", "blind", "telegram"),
}


class Settings(BaseSettings):
    """Runtime settings loaded from .env and environment variables."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    firecrawl_api_key: str = ""
    database_path: str = str(PROJECT_ROOT / "data" / "hengseng_sentiment.db")
    lookback_days: int = 10
    log_level: str = "INFO"

    @property
    def resolved_db_path(self) -> Path:
        p = Path(self.database_path)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            probe = p.parent / ".write_probe"
            probe.touch(exist_ok=True)
            probe.unlink(missing_ok=True)
            return p
        except OSError:
            return Path(tempfile.gettempdir()) / "hengseng_sentiment.db"


settings = Settings()
