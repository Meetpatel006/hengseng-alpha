"""Firecrawl Python SDK client wrapper for search, markdown scraping, and Alexandria data tools."""

from __future__ import annotations

import os
import time
from typing import Any

from firecrawl import AlexandriaCall, Firecrawl

from hengseng.config import settings


class FirecrawlError(RuntimeError):
    """Raised when the Firecrawl SDK cannot return a usable response."""


def _to_dict(obj: Any) -> Any:
    """Convert Pydantic v2 Firecrawl SDK responses to plain Python structures."""
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if isinstance(obj, dict):
        return {k: _to_dict(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_dict(v) for v in obj]
    return obj


class FirecrawlSDKClient:
    """Thread-safe wrapper around firecrawl.Firecrawl SDK with bounded retries."""

    def __init__(
        self,
        api_key: str | None = None,
        timeout: float = 60.0,
        retries: int = 2,
    ) -> None:
        self.api_key = (
            api_key
            if api_key is not None
            else (settings.firecrawl_api_key or os.environ.get("FIRECRAWL_API_KEY", ""))
        )
        self.timeout_ms = int(timeout * 1000)
        self.retries = max(0, retries)
        self._client = Firecrawl(api_key=self.api_key) if self.api_key else Firecrawl()

    def _with_retry(self, fn):
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                return _to_dict(fn())
            except Exception as exc:
                last_error = exc
                if attempt < self.retries:
                    time.sleep(1.0 * (attempt + 1))
        raise FirecrawlError(f"Firecrawl SDK call failed: {last_error}") from last_error

    def search(
        self,
        query: str,
        sources: str | list[str] = "web",
        tbs: str | None = None,
        limit: int = 8,
        country: str | None = None,
    ) -> Any:
        source_list = (
            [s.strip() for s in sources.split(",") if s.strip()]
            if isinstance(sources, str)
            else list(sources)
        )
        kwargs: dict[str, Any] = {
            "query": query,
            "sources": source_list,
            "limit": limit,
            "timeout": self.timeout_ms,
        }
        if tbs:
            kwargs["tbs"] = tbs
        if country:
            kwargs["country"] = country
        return self._with_retry(lambda: self._client.search(**kwargs))

    def scrape_markdown(
        self,
        url: str,
        only_main_content: bool = True,
        wait_for_ms: int | None = None,
    ) -> Any:
        kwargs: dict[str, Any] = {
            "url": url,
            "formats": ["markdown"],
            "only_main_content": only_main_content,
            "timeout": self.timeout_ms,
        }
        if wait_for_ms is not None:
            kwargs["wait_for"] = wait_for_ms
        return self._with_retry(lambda: self._client.scrape(**kwargs))

    def alexandria(self, tool: str, options_dict: dict[str, Any]) -> Any:
        if "/" in tool:
            provider, capability = tool.split("/", 1)
        else:
            provider, capability = tool, ""
        call = AlexandriaCall(
            provider=provider,
            capability=capability,
            options=options_dict,
        )
        return self._with_retry(
            lambda: self._client.scrape_alexandria(call, timeout=self.timeout_ms)
        )


# Backward-compatible alias used across ingestion modules and tests
FirecrawlCLI = FirecrawlSDKClient
